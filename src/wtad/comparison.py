"""Pair retained topic posts with other English posts and compare their gaps."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cache
from hashlib import sha256

import numpy as np

from . import follow_only, proximity
from .analysis_inputs import parquet_rows
from .comparison_extract import OUTPUTS, SEED, comparison_directory, extract_file_hash
from .config import PROJECT_ROOT, load_paths
from .follow_index import FollowIndex, private_directory
from .pass1_state import file_sha256, read_json, write_json
from .results_manifest import generation_record
from .rq1 import CONTRASTS, LAYERS, cohort_variants, contrast_name, induce, share
from .rq2_decomposition import _post_differences, _post_gap

DRAWS = 999
MIN_PUBLIC_POSTS = 10
MIN_PAIRED_POSTS = 1000
BALANCE_LIMIT = 0.1
POPULATIONS = ("all_accounts", "same_authors")
FEATURES = (*LAYERS, "author_followers")


def _rng(stream):
    key = int.from_bytes(sha256(stream.encode("ascii")).digest()[:8], "little")
    return np.random.default_rng(np.random.SeedSequence([SEED, key]))


def _topic_inputs(paths, topic, project):
    interactions, edges, scores, inputs = follow_only._load_inputs(paths, topic, project)
    common = cohort_variants(edges)["common"]
    populations = {"all_accounts": edges, "same_authors": induce(edges, common)}
    return interactions, populations, common["reply"], scores, inputs


def _published(results, topic):
    all_accounts = read_json(results / f"follow_null_exploratory_all_{topic}.json")["contrasts"]
    rq1 = read_json(results / f"follow_only_{topic}.json")["rq1"]
    return {"all_accounts": {name: row["primary_reference"] for name, row in all_accounts.items()},
            "same_authors": {"reply_minus_repost": rq1["primary"], **rq1["secondary"]}}


def _guard(scored, references, scores):
    for population, (authors, posts) in scored.items():
        for left, right in CONTRASTS:
            name = contrast_name(left, right)
            gaps = list(_post_differences(posts, left, right, lambda pair: scores[pair][1]))
            actual = (share(100 * sum(gap for _, gap in gaps), len(gaps)), len(gaps),
                      len({authors[post] for post, _ in gaps}))
            published = references[population][name]
            if actual != tuple(published[key] for key in ("estimate", "posts", "authors")):
                raise ValueError(f"{population} {name} differs from the published topic estimate or support.")


def _private_extract(paths, project, inputs):
    directory = comparison_directory(paths, project)
    manifest = directory / "manifest.json"
    if not manifest.is_file():
        raise RuntimeError("Run python -m wtad comparison-extract before comparison.")
    receipt = read_json(manifest)
    keys = {"seed": SEED, **{key: inputs[key] for key in ("pass1_reuse_key", "pass2_manifest_sha256")}}
    if (any(receipt.get(key) != value for key, value in keys.items())
            or any(extract_file_hash(directory / f"{name}.parquet") != receipt["file_sha256"][f"{name}.parquet"]
                   for name in OUTPUTS)):
        raise ValueError("Comparison extract differs from the inputs or file hashes. Use a fresh private comparison directory.")
    return directory, file_sha256(manifest)


def _scorability(index):
    @cache
    def followees(account):
        # A Python int would make NumPy copy the whole index on every call.
        pos = index.users.searchsorted(index.users.dtype.type(account))
        if pos == len(index.users) or index.users[pos] != account:
            return 0, None
        outgoing = index.outgoing(pos)
        return len(outgoing), int(outgoing[0]) if len(outgoing) == 1 else None

    def scorable(pair):
        actor, author = pair
        a, only_a = followees(actor)
        b, only_b = followees(author)
        return bool(a and b and only_a != author and only_b != actor)

    return scorable


def _month(date):
    if date is not None:
        year, month = divmod(date // 1_000_000, 100)
        if 1 <= month <= 12:
            return year * 12 + month - 1
    return None


@dataclass(frozen=True)
class Profile:
    author: int
    month: int | None
    counts: tuple[int, ...]
    followers: int

    def group(self, same_authors):
        bins = tuple(count.bit_length() for count in self.counts)
        return (self.author, *bins) if same_authors else (*bins, self.followers.bit_length())


def _eligible_posts(posts):
    return (post for post, layers in posts.items() if sum(bool(pairs) for pairs in layers.values()) >= 2)


def _profiles(posts, authors, dates, followers):
    return {
        post: Profile(authors[post], _month(dates.get(post)), tuple(len(posts[post].get(layer, ())) for layer in LAYERS),
                      followers(authors[post]))
        for post in _eligible_posts(posts)
    }


def _other_posts(directory, topic, cohort, eligible_topic, scorable):
    candidates, topic_dates = {}, {}
    same_authors = set(eligible_topic["same_authors"].values())
    flag = f"topic_{topic}"
    for row in parquet_rows(directory / "posts.parquet", ("post_id", "author", "date", "sampled",
                                                         "topic_israel_palestine", "topic_russia_ukraine")):
        if row[flag]:
            topic_dates[row["post_id"]] = row["date"]
        author, date = row["author"], row["date"]
        if row["topic_israel_palestine"] or row["topic_russia_ukraine"]:
            continue
        same_author = author in same_authors
        if row["sampled"] or same_author:
            candidates[row["post_id"], author] = date, row["sampled"], same_author
    months = {_month(topic_dates.get(post)) for post in eligible_topic["all_accounts"]}
    posts = {name: defaultdict(lambda: defaultdict(list)) for name in POPULATIONS}
    dates = {}
    for row in parquet_rows(directory / "reactions.parquet", ("post_id", "author", "actor", "layer")):
        post = row["post_id"], row["author"]
        if post not in candidates:
            continue
        date, sampled, same_author = candidates[post]
        pair = row["actor"], row["author"]
        all_accounts = sampled and _month(date) in months
        same_author = same_author and pair[0] in cohort
        if (all_accounts or same_author) and scorable(pair):
            dates[post] = date
            if all_accounts:
                posts["all_accounts"][post][row["layer"]].append(pair)
            if same_author:
                posts["same_authors"][post][row["layer"]].append(pair)
    return posts, dates, topic_dates


def _pair(topic, other, same_authors, rng):
    pools = defaultdict(lambda: defaultdict(list))
    for post, profile in sorted(other.items()):
        if profile.month is not None:
            pools[profile.group(same_authors)][profile.month].append(post)
    paired, used = {}, set()
    order = sorted(topic)
    for pos in rng.permutation(len(order)):
        post = order[pos]
        profile = topic[post]
        if profile.month is None:
            continue
        pool = pools.get(profile.group(same_authors), {})
        distances = defaultdict(list)
        for month in sorted(pool):
            distance = abs(month - profile.month)
            if same_authors or distance == 0:
                distances[distance].append(month)
        for distance in sorted(distances):
            months = distances[distance]
            while total := sum(len(pool[month]) for month in months):
                draw = int(rng.integers(total))
                for month in months:
                    if draw < len(pool[month]):
                        candidate = pool[month].pop(draw)
                        break
                    draw -= len(pool[month])
                if candidate[0] not in used:
                    paired[post] = candidate
                    used.add(candidate[0])
                    break
            if post in paired:
                break
    return paired


def _joint_pairs(first, second):
    return {pair for posts in (first, second) for layers in posts.values() for group in layers.values()
            for pair in group}


def _joint_scores(index, first, second):
    rows = list(proximity.score_pairs(index, _joint_pairs(first, second)))
    proximity.assign_strata(rows)
    return {(row["actor"], row["target_author"]): row["overlap_percentile"]
            for row in rows if row.get("overlap_percentile") is not None}


def _author_draws(first, second, rng):
    authors = sorted(first.keys() | second.keys())
    if not authors:
        return np.full((DRAWS, 3), np.nan)
    totals = [np.asarray([group.get(author, (0, 0)) for author in authors]) for group in (first, second)]
    probabilities = np.full(len(authors), 1 / len(authors))
    draws = np.full((DRAWS, 3), np.nan)
    for row in draws:
        weights = rng.multinomial(len(authors), probabilities)
        for side, values in enumerate(totals):
            total, count = weights @ values
            if count:
                row[side] = total / count
        row[2] = row[0] - row[1]
    return draws


def _paired_estimates(first, second, rng):
    draws = _author_draws(first, second, rng)
    points = [share(sum(total for total, _ in group.values()), sum(count for _, count in group.values()))
              for group in (first, second)]
    points.append(points[0] - points[1] if None not in points else None)
    estimates = []
    for point, values in zip(points, draws.T, strict=True):
        defined = values[np.isfinite(values)]
        estimates.append({"estimate": point, "ci95": np.quantile(defined, [0.025, 0.975]).tolist()
                          if len(defined) else None})
    return estimates


def _gaps(posts, authors, scores, left, right):
    gaps = defaultdict(list)
    for post, gap in _post_differences(posts, left, right, scores.__getitem__):
        gaps[authors[post]].append(100 * gap)
    return {author: (sum(values), len(values)) for author, values in gaps.items()}


def _balance(first, second):
    def moments(profiles):
        values = np.log1p([(*profile.counts, profile.followers) for profile in profiles])
        centered = values - values[0]
        return centered.mean(axis=0) + values[0], centered.var(axis=0)

    first_means = second_means = smds = [None] * len(FEATURES)
    if first:
        first_means, first_var = moments(first)
        second_means, second_var = moments(second)
        smds = []
        for diff, variance in zip(first_means - second_means, (first_var + second_var) / 2, strict=True):
            smds.append(float(diff / np.sqrt(variance)) if variance else (None if diff else 0.0))
    return {field: {"topic_mean": a, "other_posts_mean": b, "standardised_mean_difference": smd}
            for field, a, b, smd in zip(FEATURES, first_means, second_means, smds, strict=True)}


def _readings(enough, balanced, topic, other, difference):
    if not (enough and balanced):
        return None, None
    also = None
    if topic["estimate"] is not None and other["ci95"] is not None:
        lo, hi = other["ci95"]
        also = (topic["estimate"] > 0 and lo > 0) or (topic["estimate"] < 0 and hi < 0)
    interval = difference["ci95"]
    return also, None if interval is None else bool(interval[0] > 0 or interval[1] < 0)


def _publishable(count):
    return count == 0 or count >= MIN_PUBLIC_POSTS


def _public_histogram(values):
    counts = Counter(values)
    small = sum(count for count in counts.values() if count < MIN_PUBLIC_POSTS)
    result = {key: count for key, count in sorted(counts.items()) if count >= MIN_PUBLIC_POSTS}
    if small >= MIN_PUBLIC_POSTS:
        result["other"] = small
    elif small and result:
        del result[min(result, key=result.get)]
    return result


def _month_label(month):
    year, offset = divmod(month, 12)
    return f"{year:04d}-{offset + 1:02d}"


def _distance_label(distance):
    return ("0", "1", "2-3", "2-3", "4+")[min(distance, 4)]


def _contrast_pairs(paired, first, left, right):
    return {post: other for post, other in paired.items() if first[post].get(left) and first[post].get(right)}


def _comparison_contrast(stream, paired, first, second, profiles, other_profiles, scores, left, right, same_authors):
    selected = _contrast_pairs(paired, first, left, right)
    count = len(selected)
    visible = _publishable(count)
    sufficient = count >= MIN_PAIRED_POSTS
    balance_posts = selected if visible else {}
    balance = _balance([profiles[post] for post in balance_posts],
                       [other_profiles[post] for post in balance_posts.values()])
    differences = [row["standardised_mean_difference"] for field, row in balance.items()
                   if not same_authors or field != "author_followers"]
    balanced = bool(count and all(value is not None and abs(value) < BALANCE_LIMIT for value in differences))
    topic_posts = {post: first[post] for post in selected} if scores and visible else {}
    other_posts = {post: second[post] for post in selected.values()} if scores and visible else {}
    topic_gaps = _gaps(topic_posts, {p: profiles[p].author for p in topic_posts}, scores, left, right)
    other_gaps = _gaps(other_posts, {p: other_profiles[p].author for p in other_posts}, scores, left, right)
    topic, other, difference = _paired_estimates(topic_gaps, other_gaps, _rng(stream))
    also, differs = _readings(sufficient, balanced, topic, other, difference)
    layer_means = {}
    for side, posts in (("topic", topic_posts), ("other_posts", other_posts)):
        layer_means[side] = {layer: None if mean is None else 100 * mean for layer, mean in
                             _post_gap(posts, left, right, scores.__getitem__)["layers"].items()}
    return {
        "pairs_of_posts": count if visible else None,
        "authors": {"topic": len({profiles[p].author for p in selected}) if visible else None,
                    "other_posts": len({other_profiles[p].author for p in selected.values()}) if visible else None},
        "topic": topic, "other_posts": other, "difference": difference, "layer_means": layer_means,
        "enough_pairs": sufficient, "balanced": balanced if visible else None, "balance": balance,
        "also_there": also, "differs": differs,
    }


def _pair_posts(topic, population, first, second, profiles, other_profiles):
    same_authors = population == "same_authors"
    paired = _pair(profiles, other_profiles, same_authors, _rng(f"{topic}.comparison.{population}.pairing"))
    first = {p: first[p] for p in paired}
    second = {p: second[p] for p in paired.values()}
    for layers in second.values():
        for pairs in layers.values():
            pairs.sort()
    return paired, first, second


def _comparison(topic, population, index, paired, first, second, profiles, other_profiles):
    same_authors = population == "same_authors"
    stream = f"{topic}.comparison.{population}"
    scores = _joint_scores(index, first, second)
    count, unpaired = len(paired), len(profiles) - len(paired)
    report = {
        "eligible_topic_posts": len(profiles) if _publishable(count) and _publishable(unpaired) else None,
        "paired": count if _publishable(count) else None,
        "unpaired": unpaired if _publishable(unpaired) else None,
        "paired_posts_by_month": {
            "topic": _public_histogram(_month_label(profiles[p].month) for p in paired),
            "other_posts": _public_histogram(_month_label(other_profiles[p].month) for p in paired.values()),
        },
        "contrasts": {
            contrast_name(left, right): _comparison_contrast(
                f"{stream}.{contrast_name(left, right)}", paired, first, second, profiles,
                other_profiles, scores, left, right, same_authors)
            for left, right in CONTRASTS
        },
    }
    if same_authors:
        report["month_distance"] = _public_histogram(
            _distance_label(abs(profiles[p].month - other_profiles[q].month)) for p, q in paired.items())
    return report


def _pairing_inputs(paths, topic, project):
    _, populations, cohort, scores, inputs = _topic_inputs(paths, topic, project)
    _guard({name: follow_only._scored_posts(edges, scores) for name, edges in populations.items()},
           _published(project / "results", topic), scores)
    directory, digest = _private_extract(paths, project, inputs)
    index = FollowIndex(private_directory(paths, project) / "index")
    scorable = _scorability(index)

    topic_posts = {}
    for name, edges in populations.items():
        pairs = {(edge.actor, edge.target) for layer in edges.values() for edge in layer}
        topic_posts[name] = follow_only._scored_posts(edges, {pair for pair in pairs if scorable(pair)})
    del populations, edges, scores, pairs

    eligible = {name: {post: authors[post] for post in _eligible_posts(posts)}
                for name, (authors, posts) in topic_posts.items()}
    other_posts, other_dates, dates = _other_posts(directory, topic, cohort, eligible, scorable)

    @cache
    def followers(author):
        pos = index.targets.searchsorted(index.targets.dtype.type(author))
        return int(index.in_degrees[pos]) if pos < len(index.targets) and index.targets[pos] == author else 0

    paired_posts = {}
    for name, (authors, first) in topic_posts.items():
        second = other_posts[name]
        profiles = _profiles(first, authors, dates, followers)
        other_profiles = _profiles(second, {post: post[1] for post in second}, other_dates, followers)
        paired, first, second = _pair_posts(topic, name, first, second, profiles, other_profiles)
        paired_posts[name] = paired, first, second, profiles, {post: other_profiles[post] for post in second}
    return index, paired_posts, {"comparison_manifest_sha256": digest, **inputs}


def run_comparison(topic, *, project=PROJECT_ROOT):
    index, paired_posts, inputs = _pairing_inputs(load_paths(project), topic, project)
    comparisons = {name: _comparison(topic, name, index, *paired_posts[name]) for name in POPULATIONS}
    output = project / "results" / f"comparison_{topic}.json"
    write_json(output, {
        "status": "exploratory", "topic": topic, "units": "percentile points", "seed": SEED, "bootstrap_draws": DRAWS,
        **comparisons,
        "generation": generation_record(
            project, f"python -m wtad comparison --topic {topic}", config_names=("pass2.toml",),
            plan_sha256=file_sha256(project / "analysis_plan.md"), **inputs),
    })
    return output
