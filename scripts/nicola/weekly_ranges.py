# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "scipy", "duckdb", "numba", "pyarrow", "networkx", "igraph", "matplotlib"]
# ///
"""What does one normal week in the archive look like? A yardstick for the December 2026 sample.

Run after rebuild_networks.py:
  uv run weekly_ranges.py BLUESKY_FOLDER REPO_FOLDER
  uv run weekly_ranges.py BLUESKY_FOLDER REPO_FOLDER REACTIONS.csv FOLLOWS.csv NAME   (one new sample)
REACTIONS has the columns of private/dated_<topic>.csv; FOLLOWS has follower,followee with the complete
follow lists and a header line. The second form prints the same measures for the new sample.

Every archive week is treated like the new sample (analysis_plan.md, sections 14.2 to 14.8):
  * seven days from Friday to Thursday, as 11 to 17 December 2026
  * posts with at least two reaction types, at most 10 reactors per post and type (the project's seeded draw)
  * 'all' = all accounts; 'cohort' = author and reactor are in all three reaction types in that week
  * closeness is ranked among the pairs of that week only
  * a week counts if at least 500 posts by 300 authors (all) or 200 posts by 100 authors (cohort) can be
    compared, the limits of sections 14.5 and 14.8, checked for each contrast
Not the same: the new sample stops 48 hours after the post. The archive has no date for reposts, so all
reactions count here. Follow lists are from March 2024, so they are older or younger than the posts.

Measures, for the same post: closeness score, plain overlap and share of reactions that cross a community
border. Communities: Louvain, best of 10, on the follows among the accounts of the week.
Also the crossing share of all distinct links against 20 rewired networks, for weeks with at least 300 posts.
The same-post crossing gap of a single week changes a lot between Louvain runs. Do not use it as a yardstick.
"""
import csv
import random
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from hashlib import blake2b
from heapq import nsmallest
from multiprocessing import Pool
from pathlib import Path

import duckdb
import igraph as ig
import numpy as np

RAW, REPO, HERE = Path(sys.argv[1]), Path(sys.argv[2]), Path(__file__).resolve().parent
sys.path[:0] = [str(REPO / "src"), str(HERE)]
import network_description as nd  # noqa: E402
from wtad.follow_null import _network, _ordered_pairs, _overlaps, _percentiles  # noqa: E402

TOPICS, LAYERS = ("israel_palestine", "russia_ukraine"), ("reply", "repost", "quote")
CONTRASTS = (("quote", "repost"), ("reply", "repost"), ("reply", "quote"))
SUPPORT = {"all": (500, 300), "cohort": (200, 100)}
FIRST, WEEKS, CAP, SAMPLE_SEED, SEED = datetime(2023, 2, 17), 56, 10, 20261212, 20261216


def write(path, table):
    with open(path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows({k: f"{v:.5g}" if isinstance(v, (float, np.floating)) else v for k, v in r.items()} for r in table)


def sample(rows):
    """posts {post: (author, {layer: reactors})} after the cap, and the accounts in all three types"""
    posts, seen = {}, {layer: set() for layer in LAYERS}
    for post, author, layer, reactor in rows:
        posts.setdefault(post, (author, defaultdict(list)))[1][layer].append(reactor)
        seen[layer].update((author, reactor))
    kept = {p: (a, {k: nsmallest(CAP, v, key=lambda x: (blake2b(f"{SAMPLE_SEED}:{p}:{k}:{x}".encode()).digest(), x))
                    for k, v in cell.items()}) for p, (a, cell) in posts.items() if len(cell) >= 2}
    return kept, set.intersection(*seen.values())


def needed(posts):
    return {a for a, _ in posts.values()} | {x for _, cell in posts.values() for v in cell.values() for x in v}


def louvain(n, edges, seed):
    best = None
    graph = ig.Graph(n=n, edges=edges).simplify()
    for i in range(10):
        random.seed(f"{seed}-{i}")
        order = list(range(n))
        random.shuffle(order)
        found = ig.Graph(n=n, edges=[(order[a], order[b]) for a, b in graph.get_edgelist()]).community_multilevel()
        if best is None or found.modularity > best[0]:
            best = found.modularity, np.array(found.membership)[order]
    assert abs(graph.modularity(best[1].tolist()) - best[0]) < 1e-9
    return best


def measure(job):
    name, posts, cohort, users, lists = job
    row = {int(u): i for i, u in enumerate(users)}
    wanted = sorted({(x, a) for a, cell in posts.values() for v in cell.values() for x in v if x in row and a in row})
    base = {"sample": name, "topic_posts_used": len(posts), "accounts": len(needed(posts)), "with_follow_list": len(users)}
    if len(wanted) < 100:
        return [], [], base
    network = _network(users, lists)
    pairs, order = _ordered_pairs(np.array([(row[a], row[b]) for a, b in wanted], dtype=np.int32), network.offsets)
    sizes, common = _overlaps(network.links, network.offsets, network.self_columns, len(network.column_degrees), pairs, order)
    union = sizes.sum(1) - common
    score = 100 * _percentiles(sizes, common, 100)
    ok = ~np.isnan(score)

    inside = [(i, row[int(x)]) for i, v in enumerate(lists) for x in v[np.isin(v, users)] if int(x) != int(users[i])]
    modularity, member = louvain(len(users), inside, f"{SEED}-{name}")
    base |= {"modularity": modularity, "communities": len(set(member.tolist()))}
    value = {p: (score[i], 100 * common[i] / union[i], 100.0 * (member[row[p[0]]] != member[row[p[1]]]))
             for i, p in enumerate(wanted) if ok[i]}

    rng, gaps = np.random.default_rng(SEED), []
    for group in SUPPORT:
        cells = {p: (a, {k: [value[x, a] for x in v if (x, a) in value and (group == "all" or x in cohort)]
                         for k, v in cell.items()}) for p, (a, cell) in posts.items() if group == "all" or a in cohort}
        for left, right in CONTRASTS:
            found = [(a, np.mean(c[left], 0) - np.mean(c[right], 0)) for a, c in cells.values() if c.get(left) and c.get(right)]
            authors = {a for a, _ in found}
            line = {"sample": name, "accounts": group, "contrast": f"{left} - {right}", "posts": len(found),
                    "authors": len(authors), "counts": int(len(found) >= SUPPORT[group][0] and len(authors) >= SUPPORT[group][1])}
            if len(authors) >= 20:
                _, g = np.unique([a for a, _ in found], return_inverse=True)
                d = np.array([x for _, x in found])
                count, total = np.bincount(g), np.array([np.bincount(g, weights=d[:, j]) for j in range(3)])
                picks = rng.integers(len(count), size=(999, len(count)))
                draws = total[:, picks].sum(2) / count[picks].sum(1)
                for j, m in enumerate(("score", "overlap", "crossing")):
                    low, high = np.percentile(draws[j], [2.5, 97.5])
                    line |= {m: d[:, j].mean(), f"{m}_low": low, f"{m}_high": high}
            else:
                line |= {f"{m}{s}": "" for m in ("score", "overlap", "crossing") for s in ("", "_low", "_high")}
            gaps.append(line)

    shares = []
    for layer in LAYERS:
        links = sorted({(row[x], row[a]) for a, cell in posts.values() for x in cell.get(layer, ()) if x in row and a in row})
        if len(links) < 100:
            continue
        s, t = (list(v) for v in zip(*links))
        real = np.mean(member[s] != member[t])
        null = [np.mean(member[s] != member[nd.randomise(s, t, random.Random(f"{SEED}-{name}-{layer}-{i}"))]) for i in range(20)]
        shares.append({"sample": name, "layer": layer, "links": len(links), "crossing": real, "rewired": np.mean(null),
                       "ratio": real / np.mean(null)})
    return gaps, shares, base


def follow_lists(path, accounts, header):
    db = duckdb.connect()
    db.register("study", {"id": np.array(sorted(accounts), dtype=np.int64)})
    names = "['a', 'b']"
    found = db.execute(f"""SELECT DISTINCT a, b FROM read_csv('{path}', header = {header}, names = {names})
        WHERE a IN (SELECT id FROM study) AND a <> b ORDER BY a, b""").fetchnumpy()
    users, start = np.unique(found["a"], return_index=True)
    return dict(zip(users.tolist(), np.split(np.asarray(found["b"]), start[1:])))


def job(name, posts, cohort, lists):
    users = np.array(sorted(u for u in needed(posts) if u in lists), dtype=np.int64)
    return name, posts, cohort, users, [lists[int(u)] for u in users]


def plot(gaps, shares, base):
    nd.style()
    posts = {b["sample"]: b["topic_posts_used"] for b in base}
    fig, (left, right) = nd.plt.subplots(1, 2, figsize=(7.2, 3.1), layout="constrained")
    fig.suptitle("One-week samples from the archive", fontsize=11, x=0.01, ha="left")
    ticks = []
    for t, topic in enumerate(TOPICS):
        for i, layer in enumerate(LAYERS):
            y = 4 * t + i
            v = [r["ratio"] for r in shares if r["sample"].startswith(topic) and r["layer"] == layer and posts[r["sample"]] >= 300]
            left.plot(v, [y] * len(v), "o", color=nd.BLUE, ms=5, alpha=0.45, mec="none")
            left.plot([np.median(v)] * 2, [y - 0.32, y + 0.32], color=nd.INK, lw=1.6)
            ticks.append((y, f"{nd.TOPICS[topic]}, {layer}"))
    left.axvline(1, color=nd.INK, lw=0.8, ls="--")
    left.set_yticks(*zip(*ticks), color=nd.INK)
    left.set(xlim=(0, 1.1), xlabel="crossing links, real / chance")
    left.set_title("Community crossing, by week", loc="left")
    ticks = []
    for g, (group, colour) in enumerate((("all", nd.BLUE), ("cohort", nd.ORANGE))):
        use = [r for r in gaps if r["sample"].startswith(TOPICS[0]) and r["accounts"] == group
               and r["contrast"] == "quote - repost" and r["counts"]]
        for i, r in enumerate(use):
            y = g * (len(use) + 1.5) + i
            right.plot([r["score_low"], r["score_high"]], [y, y], color=colour, lw=1.6)
            right.plot(r["score"], y, "o", color=colour, ms=5, mec="white")
            day = datetime.fromisoformat(r["sample"].split()[1])
            ticks.append((y, f"{'all' if group == 'all' else 'three types'}, {day.day} {day:%b %Y}"))
    right.axvline(0, color=nd.INK, lw=0.8)
    right.set_yticks(*zip(*ticks), color=nd.INK)
    right.set(xlabel="quote − repost, closeness points")
    right.set_title("Israel–Palestine, weeks from", loc="left")
    for ax in (left, right):
        ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
    nd.save(fig, HERE / "fig11_weekly.pdf")


def new_sample(reactions, follows, name):
    with open(reactions, newline="") as handle:
        rows = [(int(r["post"]), int(r["author"]), r["layer"], int(r["reactor"])) for r in csv.DictReader(handle)]
    posts, cohort = sample(rows)
    gaps, shares, base = measure(job(name, posts, cohort, follow_lists(follows, needed(posts), "true")))
    for r in (base, *gaps, *shares):
        print({k: round(float(v), 4) if isinstance(v, (float, np.floating)) else v for k, v in r.items()})


def main():
    all_gaps, all_shares, all_base, summary = [], [], [], []
    for topic in TOPICS:
        weeks, early = defaultdict(list), defaultdict(list)
        with open(HERE / "private" / f"dated_{topic}.csv", newline="") as handle:
            for r in csv.DictReader(handle):
                posted = datetime.strptime(r["posted"], "%Y%m%d%H%M")
                week = (posted - FIRST).days // 7
                if week < WEEKS:
                    weeks[week].append((int(r["post"]), int(r["author"]), r["layer"], int(r["reactor"])))
                    if r["layer"] != "repost":
                        early[r["layer"]].append(datetime.strptime(r["reacted"], "%Y%m%d%H%M") - posted <= timedelta(hours=48))
        print(topic, "share within 48 hours", {k: round(np.mean(v), 4) for k, v in early.items()}, flush=True)
        samples = {w: sample(rows) for w, rows in sorted(weeks.items())}
        lists = follow_lists(RAW / "followers.csv", set().union(*(needed(p) for p, _ in samples.values())), "false")
        jobs = (job(f"{topic} {(FIRST + timedelta(7 * w)).date()}", p, c, lists) for w, (p, c) in samples.items())
        with Pool(8) as pool:
            for gaps, shares, base in pool.imap(measure, jobs):
                all_gaps += gaps
                all_shares += shares
                all_base.append(base)
        for group in SUPPORT:
            for left, right in CONTRASTS:
                use = [r for r in all_gaps if r["sample"].startswith(topic) and r["accounts"] == group
                       and r["contrast"] == f"{left} - {right}" and r["counts"]]
                for m in ("score", "overlap", "crossing"):
                    v = np.array([r[m] for r in use], float)
                    if len(v):
                        summary.append({"topic": topic, "accounts": group, "measure": f"{m}: {left} - {right}", "weeks": len(v),
                                        "median": np.median(v), "min": v.min(), "max": v.max(), "weeks_below_zero": int((v < 0).sum()),
                                        "weeks_interval_below_zero": sum(r[f"{m}_high"] < 0 for r in use),
                                        "weeks_interval_above_zero": sum(r[f"{m}_low"] > 0 for r in use)})
        good = {b["sample"] for b in all_base if b["topic_posts_used"] >= 300}  # looser limit, for the links only
        for layer in LAYERS:
            for m in ("crossing", "ratio"):
                v = np.array([r[m] for r in all_shares if r["sample"] in good and r["sample"].startswith(topic) and r["layer"] == layer])
                if len(v):
                    summary.append({"topic": topic, "accounts": "all, weeks with 300 posts", "measure": f"links {m}: {layer}", "weeks": len(v),
                                    "median": np.median(v), "min": v.min(), "max": v.max(), "weeks_below_zero": "",
                                    "weeks_interval_below_zero": "", "weeks_interval_above_zero": ""})
        print(topic, "done", flush=True)
    write(HERE / "weekly_gaps.csv", all_gaps)
    write(HERE / "weekly_crossing.csv", all_shares)
    keys = dict.fromkeys(k for b in all_base for k in b)
    write(HERE / "weekly_samples.csv", [{k: b.get(k, "") for k in keys} for b in all_base])
    write(HERE / "weekly_ranges.csv", summary)
    plot(all_gaps, all_shares, all_base)


if __name__ == "__main__":
    new_sample(*sys.argv[3:6]) if len(sys.argv) > 3 else main()
