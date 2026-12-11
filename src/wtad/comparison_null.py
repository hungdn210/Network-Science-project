"""Replay the fixed-degree follow null on the paired comparison posts."""

from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import comparison, follow_null as null, follow_null_exploratory as replay, proximity
from .config import PROJECT_ROOT, load_paths
from .follow_index import private_directory
from .follow_only import _matched_posts
from .pass1_state import file_sha256, write_json
from .results_manifest import generation_record


SIDES = ("topic", "other_posts")
OUTCOMES = (*SIDES, "difference")


def _add_differences(gaps):
    for name in replay.ALL_CONTRASTS:
        first, second = (gaps[name, side] for side in SIDES)
        gaps[name, "difference"] = None if first is None or second is None else first - second
    return gaps


def _nested(values):
    return {name: {side: values[name, side] for side in OUTCOMES} for name in replay.ALL_CONTRASTS}


def _contrast_cells(paired, first, second, lookup, scored, population, published):
    cells, support = {}, {}
    for name, layers in replay.ALL_CONTRASTS.items():
        selected = comparison._contrast_pairs(paired, first, *layers)
        count = len(selected)
        visible = comparison._publishable(count)
        support[name] = count if visible else None
        expected = published[name]
        error = f"{population} {name} post counts differ from the published comparison."
        if support[name] != expected["pairs_of_posts"]:
            raise ValueError(error)
        for side, posts, keys in zip(SIDES, (first, second), (selected, selected.values()), strict=True):
            matched = _matched_posts({post: posts[post] for post in keys}, layers)
            if len(matched) != count:
                raise ValueError(error)
            starts, indices = replay._cells(matched if visible else {}, lookup, layers)
            scored_layers = np.logical_or.reduceat(scored[indices], starts[:-1])
            actual = np.count_nonzero(scored_layers[::2] & scored_layers[1::2])
            if actual != (count if expected[side]["estimate"] is not None else 0):
                raise ValueError(error)
            cells[name, side] = starts, indices
    return cells, support


def _require_gaps(observed, population, published):
    for (name, side), actual in observed.items():
        expected = published[name][side]["estimate"]
        if not (actual is None and expected is None) and not replay._matches_gap(actual, expected):
            raise ValueError(f"{population} {name} {side} gap differs from the published comparison.")


def _prepare(index, population, paired, first, second, published, scratch):
    reference = comparison._joint_pairs(first, second)
    accounts = {account for pair in reference for account in pair}
    network, rows = replay._population_network(index, accounts, population, allow_empty=True)
    scored, pairs = replay._indexed_pairs(reference, rows, population)
    lookup = {pair: i for i, pair in enumerate(scored)}
    del reference, accounts, rows, scored
    ordered, order = null._ordered_pairs(pairs, network.offsets)
    percentiles = null._score(network, network.links, ordered, order, proximity.MIN_BIN_PAIRS)
    del ordered, order
    cells, support = _contrast_cells(paired, first, second, lookup, ~np.isnan(percentiles), population, published)
    gaps, undefined = replay._gaps(percentiles, cells, replay._weights(cells, len(pairs)))
    observed = _add_differences(gaps)
    _require_gaps(observed, population, published)
    scratch.mkdir()
    mapped = replay._map_network(network, scratch)
    counts = {"rows": len(network.self_columns), "columns": len(network.column_degrees), "edges": len(network.links),
              "reference_pairs": len(pairs), "observed_reference_undefined_pairs": undefined}
    return mapped, pairs, cells, observed, support, counts


def _prepare_comparisons(paths, topic, project, published, scratch):
    index, paired_posts, inputs = comparison._pairing_inputs(paths, topic, project)
    prepared = {}
    for name, (paired, first, second, _, _) in paired_posts.items():
        prepared[name] = _prepare(index, name, paired, first, second, published[name]["contrasts"], scratch / name)
    return prepared, inputs


def _report(schedule, enumeration, mapped, pairs, cells, observed, support, counts):
    chains = replay._run_chains(replay._mapped_chain, schedule, mapped, pairs, proximity.MIN_BIN_PAIRS, cells)
    for chain in chains:
        for draw in chain["draws"]:
            _add_differences(draw["gaps"])
    summaries = _nested(replay._summaries(chains, observed, schedule, enumeration))
    for chain in chains:
        for draw in chain["draws"]:
            draw["gaps"] = _nested(draw["gaps"])
    return {**counts, "contrasts": {name: {"pairs_of_posts": support[name], **row} for name, row in summaries.items()},
            "chains": chains}


def run_comparison_null(topic, *, project=PROJECT_ROOT):
    results = project / "results"
    comparison_bytes = (results / f"comparison_{topic}.json").read_bytes()
    published = json.loads(comparison_bytes)
    paths = load_paths(project)
    schedule = null._DEFAULT_SCHEDULE
    with TemporaryDirectory(dir=private_directory(paths, project)) as scratch:
        prepared, inputs = _prepare_comparisons(paths, topic, project, published, Path(scratch))
        enumeration = replay.enumeration_check()
        comparisons = {name: _report(schedule, enumeration, *data) for name, data in prepared.items()}
    output = results / f"comparison_null_{topic}.json"
    write_json(output, {
        "status": "exploratory", "topic": topic, "units": "percentile points", "configuration": asdict(schedule),
        "minimum_bin_pairs": proximity.MIN_BIN_PAIRS, "enumeration": enumeration, **comparisons,
        "generation": generation_record(
            project, f"python -m wtad comparison-null --topic {topic}", config_names=("pass2.toml",),
            plan_sha256=file_sha256(project / "analysis_plan.md"), comparison_sha256=sha256(comparison_bytes).hexdigest(),
            **inputs),
    })
    return output
