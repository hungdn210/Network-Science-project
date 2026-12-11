"""Measure reaction crossing in a supplied follow-network partition."""

from collections import Counter, defaultdict
import csv
from dataclasses import replace
from hashlib import file_digest, sha256
from io import StringIO
from itertools import combinations
import json
from math import isclose
from pathlib import Path
import re

import networkx as nx
import numpy as np
from sklearn.metrics import adjusted_rand_score

from .analysis_freeze import G2_TOPICS, require_follow_amendment
from .config import PROJECT_ROOT, load_paths
from .follow_only import _estimate, _load_inputs, _matched_posts, _scored_posts
from .null_config import load_nulls
from .null_reporting import MAX_DRAWS_PER_CHAIN, autocorrelations, cross_share_chains, summarize_layer
from .nulls import DirectedGraph, sample_pair_null
from .pass1_state import write_json
from .results_manifest import generation_record
from .rq1 import LAYERS, cohort_variants, distinct_pairs, induce, share
from .rq2_decomposition import _post_differences

BUNDLE = "team_bundle_2026-12-10"
RUNS = 10
CONTRASTS = {"reply_minus_repost": "reply", "quote_minus_repost": "quote"}
CHECKS = ("out_degrees", "in_degrees", "no_self_loops", "distinct_arcs")
LIMIT = ("Communities come from the follow snapshot. A direct follow pulls two accounts towards the same "
         "community, so a lower crossing share can reflect direct follows.")


def _private_csv(path, project, name):
    try:
        path = path.resolve()
        if path.is_relative_to(project.resolve()):
            raise ValueError(f"{name}: 1 CSV must lie outside the project folder.")
        return path.read_bytes()
    except (OSError, RuntimeError):
        raise ValueError(f"{name}: 1 unreadable CSV.") from None


def _csv_header(reader):
    columns = [column.strip().casefold() for column in next(reader, ())]
    index = [i for i, column in enumerate(columns) if not column or re.fullmatch(r"unnamed: \d+", column)]
    fields = {column: i for i, column in enumerate(columns) if i not in index}
    if len(index) > 1 or len(fields) + len(index) != len(columns):
        return {}, len(columns)
    return fields, len(columns)


def _csv_rows(data, name, required, *, runs=False):
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{name}: 1 CSV is not UTF-8.") from None
    required = set(required)
    for delimiter in (",", ";"):
        reader = csv.reader(StringIO(source, newline=""), delimiter=delimiter, strict=True)
        try:
            fields, width = _csv_header(reader)
        except csv.Error:
            continue
        if required <= fields.keys() and (runs or required == fields.keys()):
            break
    else:
        raise ValueError(f"{name}: wrong header (1 header, expected {', '.join(sorted(required))}).")
    if runs and len(fields) != RUNS + 1:
        raise ValueError(f"{name}: {len(fields) - 1} runs, expected exactly {RUNS}.")
    try:
        rows = list(reader)
    except csv.Error:
        raise ValueError(f"{name}: 1 malformed CSV record.") from None
    wrong_width = sum(len(row) != width for row in rows)
    if wrong_width:
        raise ValueError(f"{name}: {wrong_width} records with the wrong number of columns.")
    return fields, rows


def _numbers(values, name, field):
    invalid = sum(re.fullmatch(r"[0-9]+(?:\.0+)?", value) is None for value in values)
    if invalid:
        raise ValueError(f"{name}: {invalid} invalid {field} numbers.")
    try:
        return [int(value.partition(".")[0]) for value in values]
    except ValueError:
        raise ValueError(f"{name}: at least 1 invalid {field} number.") from None


def _require_unique(values, name, field):
    duplicates = len(values) - len(set(values))
    if duplicates:
        raise ValueError(f"{name}: {duplicates} duplicate {field}.")


def _bundle_key(path, project):
    name = "Bundle account key"
    data = _private_csv(path, project, name)
    fields, rows = _csv_rows(data, name, ("account", "number"))
    accounts, numbers = (_numbers([row[fields[field]].strip() for row in rows], name, field)
                         for field in ("account", "number"))
    _require_unique(accounts, name, "accounts")
    _require_unique(numbers, name, "bundle numbers")
    return dict(zip(accounts, numbers, strict=True)), sha256(data).hexdigest()


def _require_coverage(actual, expected, name, other=None):
    missing, extra = len(expected - actual), len(actual - expected)
    if missing or extra:
        hint = f" Covered accounts match the other topic's bundle ({other})." if other else ""
        raise ValueError(f"{name}: {missing} missing accounts, {extra} extra accounts.{hint}")


def _read_partitions(data, name, key, other_key, project, *, runs=False):
    required = ("account",) if runs else ("account", "community")
    fields, rows = _csv_rows(data, name, required, runs=runs)
    numbers = _numbers([row[fields["account"]].strip() for row in rows], name, "account")
    _require_unique(numbers, name, "accounts")
    actual, expected = set(numbers), set(key.values())
    if actual != expected:
        other_topic, path = other_key
        try:
            other, _ = _bundle_key(path, project)
        except ValueError:
            other = {}
        match = other_topic if other and actual == set(other.values()) else None
        _require_coverage(actual, expected, name, match)
    column_indices = [index for field, index in fields.items() if field != "account"]
    empty = sum(not row[index].strip() for row in rows for index in column_indices)
    if empty:
        raise ValueError(f"{name}: {empty} empty community values.")
    row_positions = {number: i for i, number in enumerate(numbers)}
    ordered = [rows[row_positions[number]] for number in key.values()]
    partitions = []
    for index in column_indices:
        codes = {}
        partitions.append(tuple(codes.setdefault(row[index], len(codes)) for row in ordered))
    return partitions


def _follow_graph(path, project, key):
    name = "Bundle follow links"
    data = _private_csv(path, project, name)
    fields, rows = _csv_rows(data, name, ("follower", "followee"))
    tails, heads = (_numbers([row[fields[field]].strip() for row in rows], name, field)
                    for field in ("follower", "followee"))
    positions = {number: i for i, number in enumerate(key.values())}
    extra = len((set(tails) | set(heads)) - positions.keys())
    if extra:
        raise ValueError(f"{name}: {extra} extra accounts.")
    links = list(zip(tails, heads, strict=True))
    _require_unique(links, name, "directed links")
    loops = sum(tail == head for tail, head in links)
    if loops:
        raise ValueError(f"{name}: {loops} self-links.")
    graph = nx.Graph()
    graph.add_nodes_from(range(len(key)))
    graph.add_edges_from((positions[tail], positions[head]) for tail, head in links)
    return graph, sha256(data).hexdigest()


def _partition_summary(graph, main, runs):
    def measure(codes):
        groups = defaultdict(set)
        for node, code in enumerate(codes):
            groups[code].add(node)
        modularity = nx.community.modularity(graph, groups.values(), resolution=1) if graph.number_of_edges() else None
        return modularity, [len(group) for group in groups.values()]

    modularity, sizes = measure(main)
    result = {
        "accounts": len(graph), "follow_links": graph.number_of_edges(), "modularity": modularity,
        "communities": len(sizes), "isolates": nx.number_of_isolates(graph),
        "single_account_communities": sizes.count(1),
        "community_sizes_at_least_10": sorted((size for size in sizes if size >= 10), reverse=True),
        "accounts_in_smaller_communities": sum(size for size in sizes if size < 10),
        "selection_verified": False,
    }
    if runs is None:
        return result
    if modularity is None:
        raise ValueError("Modularity is undefined for the main partition and all runs with 0 follow links.")
    modularities = [measure(run)[0] for run in runs]
    winner = max(range(len(runs)), key=modularities.__getitem__)
    highest = modularities[winner]
    if main not in runs or not isclose(modularity, highest, rel_tol=0, abs_tol=1e-9):
        reason = "the main partition matches no run" if main not in runs else "the main partition ranks below it"
        raise ValueError(f"Run {winner + 1} has the highest modularity ({highest:.17g}). "
                         f"Main modularity is {modularity:.17g} and {reason}.")
    ari = [float(adjusted_rand_score(a, b)) for a, b in combinations(runs, 2)]
    return result | {
        "run_modularities": [{"run": i, "modularity": value} for i, value in enumerate(modularities, 1)],
        "highest_modularity_run": winner + 1,
        "adjusted_rand_index": {"mean": float(np.mean(ari)), "min": min(ari), "max": max(ari)},
        "main_matches_run": True, "main_has_highest_modularity": True, "selection_verified": True,
    }


def _crossings(arcs, codes):
    return int(np.count_nonzero(codes[arcs[:, 0]] != codes[arcs[:, 1]]))


def _crossing_draws(graph, codes, settings):
    nodes = len(codes)
    out_degrees, in_degrees = (np.bincount(column, minlength=nodes) for column in graph.arcs.T)
    for draw in sample_pair_null(graph, settings, save_graphs=True, track_overlap=True):
        arcs = draw.graph.arcs
        tails, heads = arcs.T
        if (not np.array_equal(np.bincount(tails, minlength=nodes), out_degrees)
                or not np.array_equal(np.bincount(heads, minlength=nodes), in_degrees)
                or np.any(tails == heads) or np.unique(tails * nodes + heads).size != len(arcs)):
            raise ValueError("A reaction-pair null draw failed a fixed-degree or simple-graph check.")
        crossing = _crossings(arcs, codes)
        yield replace(draw, cells=(len(arcs) - crossing, crossing, 0, 0), graph=None)


def _pair_null(layer, arcs, codes, observed, settings):
    if not len(arcs):
        return {"interval_status": "undefined", "analytic_stub_share": None, "trials": []}
    nodes = len(codes)
    graph = DirectedGraph(arcs, np.zeros(nodes, dtype=np.uint8))
    out_stubs, in_stubs = (np.bincount(codes[column], minlength=nodes) for column in arcs.T)
    analytic = 1 - int(out_stubs @ in_stubs) / len(arcs) ** 2
    seed = int(np.random.SeedSequence(settings.seed, spawn_key=(LAYERS.index(layer),)).generate_state(1)[0])
    trials = []
    draws_per_chain = settings.pair.samples_per_chain
    while True:
        trial = replace(settings, seed=seed, pair=replace(settings.pair, samples_per_chain=draws_per_chain))
        draws = list(_crossing_draws(graph, codes, trial))
        report = summarize_layer(layer, observed, draws, settings.diagnostics)
        traces = cross_share_chains(draws)
        report |= {
            "draws_per_chain": draws_per_chain, "checks": dict.fromkeys(CHECKS, True),
            "autocorrelations": autocorrelations(traces, settings.diagnostics.acf_lags),
            "cross_share_traces": traces.tolist(),
            "chain_moves": [{"proposed": row.move_proposed, "accepted": row.move_accepted, "overlap": row.overlap}
                            for row in draws[draws_per_chain - 1::draws_per_chain]],
        }
        if report["interval_status"] != "calibrated":
            for field in ("tail_probability", "tail_exceedances", "tail_ess", "tail_mcse"):
                report[field] = None
        trials.append(report)
        if report["interval_status"] == "calibrated" or draws_per_chain >= MAX_DRAWS_PER_CHAIN:
            return {"analytic_stub_share": analytic, "trial_seed": seed, "trials": trials}
        draws_per_chain = min(MAX_DRAWS_PER_CHAIN, draws_per_chain * 2)


def _published_support(path, posts, authors):
    try:
        data = path.read_bytes()
        rq1 = json.loads(data)["rq1"]
        expected = {"reply_minus_repost": rq1["primary"],
                    "quote_minus_repost": rq1["secondary"]["quote_minus_repost"]}
        support = {name: (block["posts"], block["authors"]) for name, block in expected.items()}
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("Missing or invalid published support in the follow-only result.") from None
    for name, matched in posts.items():
        counts = len(matched), len({authors[post] for post in matched})
        for unit, actual, prior in zip(("posts", "authors"), counts, support[name], strict=True):
            if type(prior) is not int or prior < 0:
                raise ValueError(f"Invalid published {unit} count for {name} in the follow-only result.")
            if prior != actual:
                raise ValueError(f"Count of {unit} for {name} differs from the published follow-only result "
                                 f"({actual} observed, {prior} published).")
    return sha256(data).hexdigest()


def _by_run(runs, arcs, posts, positions):
    results = []
    for i, run in enumerate(runs, 1):
        def crosses(pair):
            return run[positions[pair[0]]] != run[positions[pair[1]]]

        codes = np.asarray(run)
        results.append({
            "run": i,
            "pairs": {layer: share(_crossings(layer_arcs, codes), len(layer_arcs))
                      for layer, layer_arcs in arcs.items()},
            "same_post": {name: share(100 * sum(gap for _, gap in _post_differences(posts[name], left, "repost", crosses)),
                                      len(posts[name])) for name, left in CONTRASTS.items()},
        })
    return {"status": "exploratory", "same_post_units": "percentage points", "runs": results}


def run_follow_communities(topic, communities, runs=None, *, project=PROJECT_ROOT, output_dir=None):
    plan = (project / "analysis_plan.md").read_bytes()
    require_follow_amendment(plan.decode("utf-8-sig"))
    paths = load_paths(project)
    main_data = _private_csv(communities, project, "Communities")
    run_data = _private_csv(runs, project, "Runs") if runs is not None else None
    key_dir = paths.derived / "stance_keys" / BUNDLE
    key, key_digest = _bundle_key(key_dir / f"accounts_{topic}.csv", project)
    other_topic, = (other for other in G2_TOPICS if other != topic)
    other_key = other_topic, key_dir / f"accounts_{other_topic}.csv"
    interactions, edges, scores, inputs = _load_inputs(paths, topic, project)
    cohorts = cohort_variants(edges)["common"]
    _require_coverage(key.keys(), cohorts[LAYERS[0]], "Bundle account key")
    key = dict(sorted(key.items()))
    main, = _read_partitions(main_data, "Communities", key, other_key, project)
    partitions = (_read_partitions(run_data, "Runs", key, other_key, project, runs=True)
                  if run_data is not None else None)
    graph, follow_digest = _follow_graph(
        paths.derived / "outbox" / BUNDLE / "claudio" / f"follows_{topic}.csv", project, key)
    partition = _partition_summary(graph, main, partitions)

    layers = induce(edges, cohorts)
    authors, scored = _scored_posts(layers, scores)
    posts = {name: _matched_posts(scored, (left, "repost")) for name, left in CONTRASTS.items()}
    results = project / "results"
    published_digest = _published_support(results / f"follow_only_{topic}.json", posts, authors)
    positions = {account: i for i, account in enumerate(key)}
    arcs = {layer: np.asarray([(positions[a], positions[b]) for a, b in sorted(distinct_pairs(layers[layer]))],
                              dtype=np.int64).reshape(-1, 2) for layer in LAYERS}

    def crosses(pair):
        return main[positions[pair[0]]] != main[positions[pair[1]]]

    same_post = {name: _estimate(f"{topic}.communities.{name}", posts[name], authors, crosses,
                                 "percentage points", left, "repost") for name, left in CONTRASTS.items()}
    same_post["quote_minus_repost"]["status"] = "exploratory"
    codes = np.asarray(main, dtype=np.int64)
    settings = load_nulls(project)
    pairs = {}
    for layer, layer_arcs in arcs.items():
        observed = share(_crossings(layer_arcs, codes), len(layer_arcs))
        pairs[layer] = {"distinct_pairs": len(layer_arcs), "crossing_share": observed,
                        "null": _pair_null(layer, layer_arcs, codes, observed, settings)}
    command = f"python -m wtad follow-communities --topic {topic} --communities FILE"
    hashes = {"communities_sha256": sha256(main_data).hexdigest(), "bundle_key_sha256": key_digest,
              "bundle_follows_sha256": follow_digest, "follow_only_sha256": published_digest}
    with interactions.open("rb") as stream:
        hashes["interactions_sha256"] = file_digest(stream, "sha256").hexdigest()
    payload = {"topic": topic, "status": "secondary", "partition": partition, "pairs": pairs,
               "same_post": same_post, "limit": LIMIT}
    if run_data is not None:
        command += " --runs FILE"
        hashes["runs_sha256"] = sha256(run_data).hexdigest()
        payload["by_run"] = _by_run(partitions, arcs, posts, positions)
    if output_dir is not None:
        command += " --output-dir DIR"
    payload["generation"] = generation_record(
        project, command, config_names=("project.toml", "pass2.toml", "nulls.toml"),
        plan_sha256=sha256(plan).hexdigest(), **hashes, **inputs)
    output = Path(output_dir if output_dir is not None else results) / f"follow_communities_{topic}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, payload)
    return output
