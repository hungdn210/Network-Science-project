"""Replay the fixed-degree follow null for exploratory RQ1 contrasts."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from hashlib import sha256
import json
from math import isclose
import multiprocessing as mp

import numpy as np

from . import follow_null as null, proximity
from .analysis_freeze import require_follow_amendment
from .analysis_inputs import parquet_rows, require_retained_interfaces
from .config import PROJECT_ROOT, load_paths
from .follow_index import FollowIndex, private_directory
from .follow_only import _direct_links, _filter_posts, _matched_posts, _scored_posts
from .pass1_state import write_json
from .results_manifest import generation_record
from .rq1 import cohort_variants, distinct_pairs, induce


CONTRASTS = {
    "tier_a": ("reply", "repost"),
    "tier_b": ("reply", "repost"),
    "quote_minus_repost": ("quote", "repost"),
    "reply_minus_quote": ("reply", "quote"),
}
CHECKS = ("row_sums", "column_sums", "no_self_follow", "binary")


def _contrast_posts(layers, scored, index):
    lookup = {pair: i for i, pair in enumerate(scored)}
    authors, posts = _scored_posts(layers, lookup)
    primary = _matched_posts(posts)
    links = _direct_links(index, primary)
    tier_b = _filter_posts(primary, lambda pair: not any(links[pair]))
    cells, support = {}, {}
    for name, (left, right) in CONTRASTS.items():
        eligible = tier_b if name == "tier_b" else posts
        starts, indices, matched_authors = [0], [], set()
        for post in sorted(eligible):
            reactions = eligible[post]
            if reactions.get(left) and reactions.get(right):
                matched_authors.add(authors[post])
                for layer in (left, right):
                    indices.extend(lookup[pair] for pair in reactions[layer])
                    starts.append(len(indices))
        cells[name] = np.asarray(starts, dtype=np.int64), np.asarray(indices, dtype=np.int32)
        support[name] = {"posts": (len(starts) - 1) // 2, "authors": len(matched_authors)}
    return cells, support


def _load_inputs(paths, topic, project):
    interactions, _, _, pass2_digest, reuse_key = require_retained_interfaces(paths, topic, project=project)
    pair_file, receipt = proximity.require_proximity(paths, topic, project, pass2_digest)
    index = FollowIndex(private_directory(paths, project) / "index")
    retained = proximity.retained_edges(interactions)
    cohort = cohort_variants(retained)["common"]
    layers = induce(retained, cohort)
    del retained
    cohort_pairs = set().union(*(distinct_pairs(layer) for layer in layers.values()))
    verified = {}
    for row in parquet_rows(pair_file, ("actor", "target_author", "overlap_percentile")):
        pair = row["actor"], row["target_author"]
        if pair in cohort_pairs:
            verified[pair] = row["overlap_percentile"]
    minimum = proximity.MIN_BIN_PAIRS
    if verified.keys() != cohort_pairs or receipt["minimum_bin_pairs"] != minimum:
        raise ValueError("Verified proximity scores differ from the cohort pairs or minimum bin size.")
    users = np.asarray(sorted(cohort["reply"]), dtype=np.uint32)
    positions = index.users.searchsorted(users)
    present = positions < len(index.users)
    present[present] = index.users[positions[present]] == users[present]
    users = users[present]
    if len(users) < 2:
        raise ValueError("The follow null requires at least two cohort accounts with followees.")
    network = null._network(users, [index.outgoing(pos) for pos in positions[present]])
    rows = {int(user): i for i, user in enumerate(users)}
    scored = sorted(pair for pair, percentile in verified.items() if percentile is not None)
    if any(a not in rows or b not in rows for a, b in scored):
        raise ValueError("A scored cohort pair has an account without followees.")
    pairs = np.asarray([(rows[a], rows[b]) for a, b in scored], dtype=np.int32).reshape(-1, 2)
    cells, support = _contrast_posts(layers, scored, index)
    primary = np.asarray([verified[pair] for pair in scored], dtype=float)
    provenance = {key: receipt[key] for key in ("index_manifest_sha256", "pairs_sha256", "pass2_manifest_sha256")}
    return network, pairs, minimum, cells, support, primary, len(cohort_pairs) - len(scored), {
        **provenance, "pass1_reuse_key": reuse_key,
    }


def _weights(cells, size):
    scored = np.ones(size, dtype=bool)
    return {name: null._weights(*posts, scored) for name, posts in cells.items()}


def _gaps(percentiles, cells, weights):
    scored = ~np.isnan(percentiles)
    undefined = len(scored) - int(scored.sum())
    gaps = {name: null._gap(percentiles, null._weights(*posts, scored) if undefined else weights[name])
            for name, posts in cells.items()}
    return gaps, undefined


def _sample_chain(network, pairs, minimum, cells, schedule, seed):
    offsets, own = network.offsets, network.self_columns
    row_degrees = np.diff(offsets)
    links = network.links.copy()
    rng = np.random.default_rng(seed)
    marks = np.zeros(len(network.column_degrees), dtype=np.uint8)
    pool = np.empty(2 * row_degrees.max(), dtype=np.int32)
    slots = np.empty(len(pool), dtype=np.int64)
    weights = _weights(cells, len(pairs))
    pairs, order = null._ordered_pairs(pairs, offsets)
    null._advance(links, offsets, own, marks, pool, slots, rng, len(own) * schedule.warmup_per_row)
    between = len(own) * schedule.trades_per_row
    draws = []
    for _ in range(schedule.draws):
        null._advance(links, offsets, own, marks, pool, slots, rng, between)
        *flags, _ = null._inspect(links, network.links, offsets, row_degrees, network.column_degrees, own, False)
        if not all(flags):
            raise ValueError("An exploratory null draw failed a network invariant check.")
        percentiles = null._score(network, links, pairs, order, minimum)
        gaps, undefined = _gaps(percentiles, cells, weights)
        draws.append({"gaps": gaps, "checks": dict(zip(CHECKS, flags, strict=True)), "undefined_pairs": undefined})
    return draws


def _chains(network, pairs, minimum, cells, schedule):
    seeds = np.random.SeedSequence(schedule.seed).spawn(schedule.chains)
    with ProcessPoolExecutor(max_workers=schedule.chains, mp_context=mp.get_context("spawn"),
                             max_tasks_per_child=1) as pool:
        jobs = [pool.submit(_sample_chain, network, pairs, minimum, cells, schedule, seed) for seed in seeds]
        return [{"chain": i, "draws": job.result()} for i, job in enumerate(jobs)]


def _require_support(support, published, topic):
    primary = support["tier_a"]
    if topic == "israel_palestine" and (primary["posts"], primary["authors"]) != null.PRIMARY_SUPPORT:
        raise ValueError("Tier (a) posts or authors differ from the frozen primary support.")
    rq1 = published["rq1"]
    expected = {"tier_a": rq1["primary"], "tier_b": rq1["tier_b"], **rq1["secondary"]}
    for name, counts in support.items():
        if any(type(expected[name][key]) is not int or count != expected[name][key] for key, count in counts.items()):
            raise ValueError(f"Posts or authors for {name} differ from the published follow-only result.")


def _matches_gap(actual, expected):
    return (actual is not None and type(expected) in (int, float)
            and isclose(actual, expected, rel_tol=0, abs_tol=1e-9))


def _require_draws(chains, published):
    expected = published["chains"]
    if len(chains) != len(expected):
        raise ValueError("The number of chains differs from the published follow null.")
    for chain, reference in zip(chains, expected, strict=True):
        if chain["chain"] != reference["chain"] or len(chain["draws"]) != len(reference["draws"]):
            raise ValueError("Chain order or draw count differs from the published follow null.")
        for draw, saved in zip(chain["draws"], reference["draws"], strict=True):
            if not _matches_gap(draw["gaps"]["tier_a"], saved["gap"]):
                raise ValueError("A tier (a) draw differs from the published follow null.")


def run_follow_null_exploratory(topic, *, project=PROJECT_ROOT):
    plan = (project / "analysis_plan.md").read_bytes()
    require_follow_amendment(plan.decode("utf-8-sig"))
    results = project / "results"
    primary_bytes = (results / f"follow_null_{topic}.json").read_bytes()
    main_bytes = (results / f"follow_only_{topic}.json").read_bytes()
    published, main = json.loads(primary_bytes), json.loads(main_bytes)
    schedule = null._DEFAULT_SCHEDULE
    if published["configuration"] != asdict(schedule):
        raise ValueError("The schedule differs from the published follow null.")
    network, pairs, minimum, cells, support, primary, excluded, provenance = _load_inputs(
        load_paths(project), topic, project)
    _require_support(support, main, topic)
    ordered, order = null._ordered_pairs(pairs, network.offsets)
    percentiles = null._score(network, network.links, ordered, order, minimum)
    weights = _weights(cells, len(pairs))
    observed, undefined = _gaps(percentiles, cells, weights)
    if not _matches_gap(observed["tier_a"], published["observed_gap"]):
        raise ValueError("The observed tier (a) gap differs from the published follow null.")
    chains = _chains(network, pairs, minimum, cells, schedule)
    _require_draws(chains, published)

    summaries = {}
    for name in CONTRASTS:
        contrast_chains = [{"draws": [{"gap": d["gaps"][name], "checks": d["checks"]} for d in c["draws"]]}
                           for c in chains]
        summaries[name] = support[name] | null._summarize(contrast_chains, observed[name], schedule)
    generation = generation_record(
        project, f"python -m wtad follow-null-exploratory --topic {topic}", config_names=("pass2.toml",),
        plan_sha256=sha256(plan).hexdigest(), follow_null_sha256=sha256(primary_bytes).hexdigest(),
        follow_only_sha256=sha256(main_bytes).hexdigest(), **provenance,
    )
    output = results / f"follow_null_exploratory_{topic}.json"
    write_json(output, {
        "status": "exploratory", "topic": topic, "units": "percentile points", "configuration": asdict(schedule),
        "reference_pairs": len(pairs), "pairs_excluded_in_observed_network": excluded,
        "observed_cohort_reference_undefined_pairs": undefined,
        "primary_gap_all_retained_reference": null._gap(primary, weights["tier_a"]),
        "contrasts": summaries, "chains": chains, "generation": generation,
    })
    return output
