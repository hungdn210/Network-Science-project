"""Replay the fixed-degree follow null for exploratory RQ1 contrasts."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from itertools import combinations, product
import json
from math import isclose
import multiprocessing as mp
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.stats import chisquare

from . import follow_null as null, proximity
from .analysis_freeze import require_follow_amendment
from .analysis_inputs import parquet_rows, require_retained_interfaces
from .config import PROJECT_ROOT, load_paths
from .follow_index import FollowIndex, private_directory
from .follow_only import _direct_links, _estimate, _filter_posts, _matched_posts, _scored_posts
from .pass1_state import write_json
from .results_manifest import generation_record
from .rq1 import CONTRASTS as LAYER_CONTRASTS, cohort_variants, contrast_name, distinct_pairs, induce


CONTRASTS = {
    "tier_a": ("reply", "repost"),
    "tier_b": ("reply", "repost"),
    "quote_minus_repost": ("quote", "repost"),
    "reply_minus_quote": ("reply", "quote"),
}
ALL_CONTRASTS = {contrast_name(*layers): layers for layers in LAYER_CONTRASTS}
CHECKS = ("row_sums", "column_sums", "no_self_follow", "binary")
NETWORK_ARRAYS = ("links", "offsets", "self_columns", "column_degrees")


def _cells(posts, lookup, layers):
    starts, indices = [0], []
    for post in sorted(posts):
        for layer in layers:
            indices.extend(lookup[pair] for pair in posts[post][layer])
            starts.append(len(indices))
    return np.asarray(starts, dtype=np.int64), np.asarray(indices, dtype=np.int32)


def _contrast_posts(layers, scored, index):
    lookup = {pair: i for i, pair in enumerate(scored)}
    authors, posts = _scored_posts(layers, lookup)
    primary = _matched_posts(posts)
    links = _direct_links(index, primary)
    tier_b = _filter_posts(primary, lambda pair: not any(links[pair]))
    cells, support = {}, {}
    for name, reactors in CONTRASTS.items():
        matched = tier_b if name == "tier_b" else _matched_posts(posts, reactors)
        cells[name] = _cells(matched, lookup, reactors)
        support[name] = {"posts": len(matched), "authors": len({authors[post] for post in matched})}
    return cells, support


def _load_population(paths, topic, project, population):
    interactions, _, _, pass2_digest, reuse_key = require_retained_interfaces(paths, topic, project=project)
    pair_file, receipt = proximity.require_proximity(paths, topic, project, pass2_digest)
    index = FollowIndex(private_directory(paths, project) / "index")
    layers = proximity.retained_edges(interactions)
    if population == "cohort":
        cohort = cohort_variants(layers)["common"]
        layers = induce(layers, cohort)
    population_pairs = set().union(*(distinct_pairs(layer) for layer in layers.values()))
    accounts = (cohort["reply"] if population == "cohort" else
                {account for pair in population_pairs for account in pair})
    verified = {}
    for row in parquet_rows(pair_file, ("actor", "target_author", proximity.PRIMARY, "overlap_percentile")):
        pair = row["actor"], row["target_author"]
        if pair in population_pairs:
            verified[pair] = row[proximity.PRIMARY], row["overlap_percentile"]
    minimum = proximity.MIN_BIN_PAIRS
    if verified.keys() != population_pairs or receipt["minimum_bin_pairs"] != minimum:
        raise ValueError(f"Verified proximity scores differ from the {population} pairs or minimum bin size.")
    provenance = {key: receipt[key] for key in ("index_manifest_sha256", "pairs_sha256", "pass2_manifest_sha256")}
    return layers, accounts, verified, minimum, {**provenance, "pass1_reuse_key": reuse_key}, index


def _load_cohort(paths, topic, project):
    return _load_population(paths, topic, project, "cohort")


def _indexed_network(index, users, positions):
    lists = [index.outgoing(pos) for pos in positions]
    offsets = np.r_[0, np.cumsum([len(row) for row in lists], dtype=np.int64)]
    # An inverse sort of all links would need several arrays as large as the network.
    ordered = np.concatenate(lists) if lists else np.empty(0, dtype=index.users.dtype)
    ordered.sort()
    first = np.empty(len(ordered), dtype=bool)
    first[:1] = True
    np.not_equal(ordered[1:], ordered[:-1], out=first[1:])
    columns = ordered[first]
    del ordered, first
    links = np.empty(offsets[-1], dtype=np.int32)
    degrees = np.zeros(len(columns), dtype=np.int32)
    for start, row in zip(offsets[:-1], lists, strict=True):
        for i in range(0, len(row), 1_000_000):
            targets = columns.searchsorted(row[i:i + 1_000_000])
            links[start + i:start + i + len(targets)] = targets
            degrees[targets] += 1
    own = columns.searchsorted(users).astype(np.int32)
    present = own < len(columns)
    present[present] = columns[own[present]] == users[present]
    own[~present] = -1
    return null._Network(links, offsets, own, degrees)


def _population_network(index, accounts, population, *, allow_empty=False):
    users = np.asarray(sorted(accounts), dtype=np.uint32)
    positions = index.users.searchsorted(users)
    present = positions < len(index.users)
    present[present] = index.users[positions[present]] == users[present]
    users = users[present]
    if len(users) < 2 and (accounts or not allow_empty):
        raise ValueError(f"The follow null requires at least two {population} accounts with followees.")
    network = _indexed_network(index, users, positions[present])
    return network, {int(user): i for i, user in enumerate(users)}


def _cohort_network(index, cohort):
    return _population_network(index, cohort, "cohort")


def _reference_pairs(verified, rows, population="cohort"):
    return _indexed_pairs((pair for pair, (_, percentile) in verified.items() if percentile is not None), rows, population)


def _indexed_pairs(reference, rows, population):
    scored = sorted(reference)
    if any(a not in rows or b not in rows for a, b in scored):
        raise ValueError(f"A scored {population} pair has an account without followees.")
    pairs = np.asarray([(rows[a], rows[b]) for a, b in scored], dtype=np.int32).reshape(-1, 2)
    return scored, pairs


def _load_inputs(paths, topic, project):
    layers, cohort, verified, minimum, provenance, index = _load_cohort(paths, topic, project)
    network, rows = _cohort_network(index, cohort)
    scored, pairs = _reference_pairs(verified, rows)
    cells, support = _contrast_posts(layers, scored, index)
    primary = np.asarray([verified[pair][1] for pair in scored], dtype=float)
    return network, pairs, minimum, cells, support, primary, len(verified) - len(scored), provenance


def _weights(cells, size):
    scored = np.ones(size, dtype=bool)
    return {name: null._weights(*posts, scored) for name, posts in cells.items()}


def _gaps(percentiles, cells, weights):
    scored = ~np.isnan(percentiles)
    undefined = len(scored) - int(scored.sum())
    gaps = {name: null._gap(percentiles, null._weights(*posts, scored) if undefined else weights[name])
            for name, posts in cells.items()}
    return gaps, undefined


def _replay_draws(network, pairs, schedule, seed, *, links=None):
    offsets, own = network.offsets, network.self_columns
    row_degrees = np.diff(offsets)
    if links is None:
        links = network.links.copy()
    rng = np.random.default_rng(seed)
    marks = np.zeros(len(network.column_degrees), dtype=np.uint8)
    pool = np.empty(2 * row_degrees.max(initial=0), dtype=np.int32)
    slots = np.empty(len(pool), dtype=np.int64)
    pairs, order = null._ordered_pairs(pairs, offsets)
    null._advance(links, offsets, own, marks, pool, slots, rng, len(own) * schedule.warmup_per_row)
    between = len(own) * schedule.trades_per_row
    for _ in range(schedule.draws):
        null._advance(links, offsets, own, marks, pool, slots, rng, between)
        *flags, _ = null._inspect(links, network.links, offsets, row_degrees, network.column_degrees, own, False)
        yield links, pairs, order, dict(zip(CHECKS, flags, strict=True))
        if not all(flags):
            break


def _sample_chain(network, pairs, minimum, cells, schedule, seed, *, strict=True, links=None):
    weights = _weights(cells, len(pairs))
    draws = []
    for links, pairs, order, checks in _replay_draws(network, pairs, schedule, seed, links=links):
        if not all(checks.values()):
            if strict:
                raise ValueError("An exploratory null draw failed a network invariant check.")
            draws.append({"gaps": dict.fromkeys(cells), "checks": checks, "undefined_pairs": None})
            break
        percentiles = null._score(network, links, pairs, order, minimum)
        gaps, undefined = _gaps(percentiles, cells, weights)
        draws.append({"gaps": gaps, "checks": checks, "undefined_pairs": undefined})
    return draws


def _run_chains(worker, schedule, *inputs):
    seeds = np.random.SeedSequence(schedule.seed).spawn(schedule.chains)
    with ProcessPoolExecutor(max_workers=schedule.chains, mp_context=mp.get_context("spawn"),
                             max_tasks_per_child=1) as pool:
        jobs = [pool.submit(worker, *inputs, schedule, seed) for seed in seeds]
        return [{"chain": i, "draws": job.result()} for i, job in enumerate(jobs)]


def _chains(network, pairs, minimum, cells, schedule):
    return _run_chains(_sample_chain, schedule, network, pairs, minimum, cells)


def _map_network(network, scratch):
    paths = [scratch / f"{name}.npy" for name in NETWORK_ARRAYS]
    for name, path in zip(NETWORK_ARRAYS, paths, strict=True):
        np.save(path, getattr(network, name), allow_pickle=False)
    return paths


def _open_network(paths, *, link_mode="r"):
    return null._Network(*(np.load(path, mmap_mode=mode, allow_pickle=False)
                           for path, mode in zip(paths, (link_mode, "r", "r", "r"), strict=True)))


def _mapped_chain(paths, pairs, minimum, cells, schedule, seed):
    network = _open_network(paths, link_mode="c")
    return _sample_chain(network, pairs, minimum, cells, schedule, seed, strict=False, links=network.links)


def enumeration_check():
    network = null._network(np.arange(3), [np.array(row) for row in ([1, 3], [2], [0])])
    degrees = np.diff(network.offsets)
    possible = [combinations([c for c in range(4) if c != i], size) for i, size in enumerate(degrees)]
    states = {matrix: 0 for matrix in product(*possible)
              if np.array_equal(np.bincount(np.concatenate(matrix), minlength=4), network.column_degrees)}
    links = network.links.copy()
    marks = np.zeros(4, dtype=np.uint8)
    pool = np.empty(4, dtype=np.int32)
    slots = np.empty(4, dtype=np.int64)
    rng = np.random.default_rng(301)
    for _ in range(12_000):
        null._advance(links, network.offsets, network.self_columns, marks, pool, slots, rng, 30)
        matrix = tuple(tuple(sorted(row)) for row in np.split(links, network.offsets[1:-1]))
        if matrix not in states:
            return {"passed": False, "enumerated_matrices": len(states), "uniformity_p": None}
        states[matrix] += 1
    p = float(chisquare(list(states.values())).pvalue)
    return {"passed": all(states.values()) and p > .01, "enumerated_matrices": len(states), "uniformity_p": p}


def _summaries(chains, observed, schedule, enumeration=None):
    summaries = {}
    for name, gap in observed.items():
        contrast_chains = [{"draws": [{"gap": d["gaps"][name], "checks": d["checks"]} for d in c["draws"]]}
                           for c in chains]
        summary = null._summarize(contrast_chains, gap, schedule)
        if enumeration is not None and not enumeration["passed"]:
            summary["validated"] = False
            summary["tail_probability"] = None
            summary["validation_reasons"].append("The full enumeration check failed.")
        summaries[name] = summary
    return summaries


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


def _run_all(topic, project, plan):
    results = project / "results"
    main_bytes = (results / f"follow_only_{topic}.json").read_bytes()
    published = json.loads(main_bytes)["rq1"]["robustness"]["all_retained"]
    paths = load_paths(project)
    layers, accounts, verified, minimum, provenance, index = _load_population(paths, topic, project, "all retained")
    network, rows = _population_network(index, accounts, "all retained")
    scored, pairs = _reference_pairs(verified, rows, "all-retained")
    lookup = {pair: i for i, pair in enumerate(scored)}
    authors, posts = _scored_posts(layers, lookup)
    cells, estimates = {}, {}
    for name, reactors in ALL_CONTRASTS.items():
        matched = _matched_posts(posts, reactors)
        stream = f"{topic}.robustness.all_retained"
        if name != "reply_minus_repost":
            stream += f".{name}"
        estimates[name] = _estimate(stream, matched, authors, lambda pair: verified[pair][1],
                                    "percentile points", *reactors)
        cells[name] = _cells(matched, lookup, reactors)
    if estimates["reply_minus_repost"] != published:
        raise ValueError("The reply minus repost estimate differs from the published all-retained follow-only result.")

    schedule = null._DEFAULT_SCHEDULE
    ordered, order = null._ordered_pairs(pairs, network.offsets)
    percentiles = null._score(network, network.links, ordered, order, minimum)
    observed, undefined = _gaps(percentiles, cells, _weights(cells, len(pairs)))
    enumeration = enumeration_check()
    with TemporaryDirectory(dir=private_directory(paths, project)) as scratch:
        mapped = _map_network(network, Path(scratch))
        chains = _run_chains(_mapped_chain, schedule, mapped, pairs, minimum, cells)
    summaries = _summaries(chains, observed, schedule, enumeration)
    output = results / f"follow_null_exploratory_all_{topic}.json"
    write_json(output, {
        "status": "exploratory", "topic": topic, "population": "all retained accounts",
        "units": "percentile points", "configuration": asdict(schedule), "enumeration": enumeration,
        "reference_pairs": len(pairs), "pairs_excluded_in_observed_network": len(verified) - len(scored),
        "observed_reference_undefined_pairs": undefined,
        "rows": len(network.self_columns), "columns": len(network.column_degrees), "edges": len(network.links),
        "contrasts": {name: {"posts": estimate["posts"], "authors": estimate["authors"],
                             "primary_reference": estimate, **summaries[name]}
                      for name, estimate in estimates.items()},
        "chains": chains, "generation": generation_record(
            project, f"python -m wtad follow-null-exploratory --topic {topic} --population all",
            config_names=("pass2.toml",), plan_sha256=sha256(plan).hexdigest(),
            follow_only_sha256=sha256(main_bytes).hexdigest(), **provenance),
    })
    return output


def run_follow_null_exploratory(topic, *, population="cohort", project=PROJECT_ROOT):
    plan = (project / "analysis_plan.md").read_bytes()
    require_follow_amendment(plan.decode("utf-8-sig"))
    if population == "all":
        return _run_all(topic, project, plan)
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

    summaries = {name: support[name] | summary for name, summary in _summaries(chains, observed, schedule).items()}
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
