"""Run the frozen section 16 follow comparisons on the December sample."""

from contextlib import closing
from hashlib import file_digest
from importlib.metadata import version
from itertools import combinations
from math import isfinite, log1p
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from time import perf_counter

import networkx as nx
import numpy as np
from sklearn.metrics import adjusted_rand_score

from .. import follow_communities, follow_only
from ..config import PROJECT_ROOT
from ..pass1_state import file_sha256, read_json, run_lock, write_json
from ..proximity import _contains
from ..rq1 import share
from ..rq2_decomposition import _post_differences
from .analysis import _day, _prepare
from .sample import COHORT_CONTRASTS, CONTRASTS, LAYERS, connect, now_us, private_directory


ALL_CONTRASTS = CONTRASTS | COHORT_CONTRASTS
SEEDS = range(1, 11)
PRIMARY = "quote_minus_repost"
COHORT_PRIMARY = f"cohort_{PRIMARY}"

# Section 16.4, in table order within each topic.
WEEKLY_RANGES = {
    "israel_palestine": (
        ("reply", "Israel–Palestine reply crossing, real / chance", 23, 0.59, 0.51, 0.69),
        ("repost", "Israel–Palestine repost crossing, real / chance", 23, 0.58, 0.49, 0.65),
        ("quote", "Israel–Palestine quote crossing, real / chance", 23, 0.67, 0.57, 0.77),
        ("score_all", "Israel–Palestine quote minus repost, score, all accounts", 5, -0.4, -1.4, 0.6),
        ("score_cohort", "Israel–Palestine quote minus repost, score, accounts with all three reactions", 5, -2.3, -5.2, 0.9),
        ("overlap_all", "Israel–Palestine quote minus repost, plain overlap, all accounts", 5, -0.06, -0.14, 0.04),
        ("overlap_cohort", "Israel–Palestine quote minus repost, plain overlap, accounts with all three reactions",
         5, -0.25, -0.60, 0.16),
    ),
    "russia_ukraine": (
        ("reply", "Russia–Ukraine reply crossing, real / chance", 24, 0.51, 0.43, 0.61),
        ("repost", "Russia–Ukraine repost crossing, real / chance", 24, 0.54, 0.45, 0.63),
        ("quote", "Russia–Ukraine quote crossing, real / chance", 24, 0.60, 0.40, 0.71),
    ),
}


def _overlap(reactor_list, author_list, reactor, author):
    """Match the focal-account exclusion in scripts/rq1_plain_overlap.py."""
    reactor_degree = len(reactor_list) - int(_contains(reactor_list, author))
    author_degree = len(author_list) - int(_contains(author_list, reactor))
    # Self-follows are absent, so neither focal account can occur in the intersection.
    common = len(np.intersect1d(reactor_list, author_list, assume_unique=True))
    union = reactor_degree + author_degree - common
    return (common / union if union else 0.0), reactor_degree, author_degree, union == 0


def _pair_metrics(index, pairs):
    outgoing = {account: index.outgoing(row) for row, account in enumerate(index.users)}
    metrics = {}
    empty_unions = 0
    for reactor, author in pairs:
        overlap, reactor_degree, author_degree, empty = _overlap(outgoing[reactor], outgoing[author], reactor, author)
        metrics[reactor, author] = (overlap, log1p(reactor_degree), log1p(author_degree))
        empty_unions += empty
    return metrics, empty_unions


def _residualize(metrics):
    names = ("intercept", "log_author", "log_reactor", "interaction")
    if not metrics:
        return {}, {"fit_pairs": 0, "rank": 0, "coefficients_pp": dict.fromkeys(names)}
    jaccard, reactor, author = np.asarray(list(metrics.values()), dtype=float).T
    design = np.column_stack((np.ones(len(jaccard)), author, reactor, author * reactor))
    coefficients, _, rank, _ = np.linalg.lstsq(design, jaccard, rcond=None)
    return dict(zip(metrics, (jaccard - design @ coefficients).tolist(), strict=True)), {
        "fit_pairs": len(metrics), "rank": int(rank),
        "coefficients_pp": dict(zip(names, (100 * coefficients).tolist(), strict=True)),
    }


def _contrasts(topic, matched, authors, outcome, units="percentage points"):
    # Use the same author resamples as live-analysis for each matched contrast.
    return {name: follow_only._estimate(f"live.{topic}.{name}", matched[name], authors, outcome, units, *layers)
            for name, layers in ALL_CONTRASTS.items()}


def _plain_overlap(topic, index, scores, matched, authors):
    metrics, empty_unions = _pair_metrics(index, scores)
    residuals, model = _residualize(metrics)
    return {
        "empty_unions": empty_unions,
        "jaccard": _contrasts(topic, matched, authors, lambda pair: metrics[pair][0]),
        "length_model": model,
        "residual": _contrasts(topic, matched, authors, residuals.__getitem__),
        # The estimator multiplies by 100. The archive length gap uses unscaled logs.
        "reactor_log_followees": _contrasts(topic, matched, authors, lambda pair: metrics[pair][1] / 100,
                                           "log(1 + followees)"),
    }


def _follow_graph(index):
    rows = np.flatnonzero(index.offsets[1:] != index.offsets[:-1])
    nodes = index.users[rows].tolist()
    node_ids = dict(zip(nodes, nodes, strict=True))
    graph = nx.Graph()
    graph.add_nodes_from(nodes)
    # The index sorts both users and each follow list by ID. Reuse each Python node key.
    for node, row in zip(nodes, rows, strict=True):
        targets = map(node_ids.get, index.outgoing(row).tolist())
        graph.add_edges_from((node, target) for target in targets if target is not None)
    return graph


def _partitions(graph, positions):
    reports, runs = [], []
    links = graph.number_of_edges()
    for seed in SEEDS:
        started = perf_counter()
        groups = nx.community.louvain_communities(graph, resolution=1, seed=seed, weight=None)
        groups.sort(key=lambda group: (-len(group), min(group)))
        modularity = nx.community.modularity(graph, groups, resolution=1, weight=None) if links else None
        codes = np.empty(len(graph), dtype=np.int32)
        for code, group in enumerate(groups):
            codes[[positions[node] for node in group]] = code
        runs.append(codes)
        reports.append({"seed": seed, "modularity": modularity, "elapsed_seconds": perf_counter() - started})

    # max keeps the first maximum, and seeds are visited in ascending order.
    chosen = max(range(len(runs)), key=lambda i: reports[i]["modularity"]) if links else 0
    sizes = np.bincount(runs[chosen]).tolist()
    ari = [float(adjusted_rand_score(a, b)) for a, b in combinations(runs, 2)]
    return {
        "accounts": len(graph), "follow_links": links, "isolates": nx.number_of_isolates(graph),
        "chosen_seed": reports[chosen]["seed"], "modularity": reports[chosen]["modularity"],
        "communities": len(sizes), "single_account_communities": sizes.count(1),
        "community_sizes_at_least_10": [size for size in sizes if size >= 10],
        "accounts_in_smaller_communities": sum(size for size in sizes if size < 10),
        "runs": reports, "adjusted_rand_index": {"mean": float(np.mean(ari)), "min": min(ari), "max": max(ari)},
    }, runs


def _layer_arcs(posts, scores, members, positions):
    groups = {name: {layer: set() for layer in LAYERS} for name in ("all_accounts", "cohort")}
    post_counts = {name: dict.fromkeys(LAYERS, 0) for name in groups}
    for reactions in posts.values():
        for layer, observed in reactions.items():
            scored = [pair for pair in observed if pair in scores]
            cohort = [(a, b) for a, b in scored if a in members and b in members]
            for name, pairs in (("all_accounts", scored), ("cohort", cohort)):
                groups[name][layer].update(pairs)
                post_counts[name][layer] += bool(pairs)
    arcs = {name: {layer: np.asarray([(positions[a], positions[b]) for a, b in sorted(pairs)],
                                    dtype=np.int64).reshape(-1, 2) for layer, pairs in layers.items()}
            for name, layers in groups.items()}
    return arcs, post_counts


def _crossing_shares(arcs, codes):
    return {name: {layer: share(follow_communities._crossings(pairs, codes), len(pairs))
                   for layer, pairs in layers.items()} for name, layers in arcs.items()}


def _crossing_nulls(arcs, codes, shares, settings):
    groups = {}
    for name, layers in arcs.items():
        groups[name] = {}
        for layer, pairs in layers.items():
            observed = shares[name][layer]
            null = follow_communities._pair_null(layer, pairs, codes, observed, settings)
            chance = null["trials"][-1]["null_mean"] if null["trials"] else None
            groups[name][layer] = {"crossing_share": observed, "chance": chance,
                                   "ratio": share(observed, chance), "null": null}
    return groups


def _crosses(positions, codes):
    def outcome(pair):
        return bool(codes[positions[pair[0]]] != codes[positions[pair[1]]])

    return outcome


def _by_run(runs, arcs, matched, positions):
    reports = []
    for seed, codes in zip(SEEDS, runs, strict=True):
        outcome = _crosses(positions, codes)
        same_post = {}
        for name, (left, right) in ALL_CONTRASTS.items():
            posts = matched[name]
            gaps = _post_differences(posts, left, right, outcome)
            same_post[name] = share(100 * sum(gap for _, gap in gaps), len(posts))
        reports.append({"seed": seed, "crossing_shares": _crossing_shares(arcs, codes), "same_post": same_post})
    return {"same_post_units": "percentage points", "runs": reports}


def _read_scores(path, expected=None, *, required=False):
    try:
        result = read_json(path)
    except FileNotFoundError:
        if required:
            raise RuntimeError(f"results/{path.name} is missing. Run live-analysis first.") from None
        return None, None
    except ValueError:
        raise ValueError("The live-analysis result has invalid score estimates.") from None
    if expected is not None:
        generation = result.get("generation") if isinstance(result, dict) else None
        if not isinstance(generation, dict):
            raise RuntimeError("The live-analysis result has no generation record. Run live-analysis again first.")
        if ([result.get(key) for key in ("topic", "mode")] != [expected["topic"], expected["mode"]]
                or [generation.get(key) for key in ("database_sha256", "plan_sha256")]
                != [expected["database_sha256"], expected["plan_sha256"]]):
            raise RuntimeError("The live-analysis result belongs to another topic, mode, database or plan. "
                               "Run live-analysis again first.")
    try:
        estimates = result["estimates"]
        values = [estimates[name]["estimate"] for name in (PRIMARY, COHORT_PRIMARY)]
        if any(value is not None and (type(value) not in (int, float) or not isfinite(value)) for value in values):
            raise ValueError
    except (ValueError, KeyError, TypeError, OverflowError):
        raise ValueError("The live-analysis result has invalid score estimates.") from None
    return values


def _yardstick(topic, crossing, overlap, scores=(None, None)):
    values = {layer: crossing["all_accounts"][layer]["ratio"] for layer in LAYERS}
    if topic == "israel_palestine":
        values["overlap_all"] = overlap[PRIMARY]["estimate"]
        values["overlap_cohort"] = overlap[COHORT_PRIMARY]["estimate"]
        values["score_all"], values["score_cohort"] = scores
    return [
        {"measure": measure, "weeks": weeks, "median": median, "lowest": lowest, "highest": highest,
         "december_value": values[key],
         "within_weekly_range": None if values[key] is None else lowest <= values[key] <= highest}
        for key, measure, weeks, median, lowest, highest in WEEKLY_RANGES[topic]
    ]


def run(topic, *, pilot=False, project=PROJECT_ROOT, now=now_us):
    directory = private_directory(project)
    database = directory / "sample.sqlite"
    if not database.is_file():
        raise ValueError("No live sample exists. Run live-harvest first.")
    current = now()
    mode = "pilot" if pilot else "complete"
    plan_digest = file_sha256(project / "analysis_plan.md")
    with run_lock(directory / f"exploratory_{topic}"), TemporaryDirectory(dir=directory) as workspace:
        with run_lock(directory / "harvest"), run_lock(directory / "follows"), closing(connect(database)) as db:
            index, authors, posts, scores, matched, members = _prepare(
                db, topic, current, Path(workspace), pilot=pilot, incomplete=False, exploratory=True)
            if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                raise RuntimeError("The live database is busy. Try analysis again after the current reader finishes.")
            with database.open("rb") as data:
                digest = file_digest(data, "sha256").hexdigest()
        registered = (None, None)
        if topic == "israel_palestine":
            registered = _read_scores(project / "results" / f"live_2026_{topic}.json", {
                "topic": topic, "mode": mode, "database_sha256": digest, "plan_sha256": plan_digest},
                required=not pilot)

        overlap = _plain_overlap(topic, index, scores, matched, authors)
        graph = _follow_graph(index)
        del index
        positions = {node: i for i, node in enumerate(graph)}
        partition, runs = _partitions(graph, positions)
        del graph
        arcs, post_counts = _layer_arcs(posts, scores, members, positions)
        codes = runs[partition["chosen_seed"] - 1]

        observed = _crossing_shares(arcs, codes)
        crossing = _crossing_nulls(arcs, codes, observed, follow_communities.load_nulls(project))
        result = {
            "topic": topic, "status": "exploratory", "plan_section": "16", "mode": mode,
            "counts": {"eligible_posts": len(posts), "eligible_authors": len(set(authors.values())),
                       "distinct_scored_pairs": len(scores),
                       "posts_with_scored_pairs_by_layer": post_counts,
                       "distinct_scored_pairs_by_layer": {name: {layer: len(pairs) for layer, pairs in layers.items()}
                                                          for name, layers in arcs.items()}},
            "bootstrap": {"draws": follow_only.DRAWS, "seed": follow_only.SEED},
            "plain_overlap": overlap, "partition": partition,
            "crossing": {"pairs": crossing, "same_post": _contrasts(topic, matched, authors, _crosses(positions, codes)),
                         "by_run": _by_run(runs, arcs, matched, positions)},
            "yardstick": _yardstick(topic, crossing, overlap["jaccard"], registered),
            "generation": {"day_utc": _day(current), "database_sha256": digest,
                           "plan_sha256": plan_digest,
                           "package_versions": {"python": platform.python_version(), **{
                               name: version(name) for name in (
                                   "wtad", "numpy", "numba", "scipy", "pyarrow", "networkx", "scikit-learn")}}},
        }
        output = project / "results" / f"live_2026_exploratory_{topic}.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        write_json(output, result)
    return output
