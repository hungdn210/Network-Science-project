"""Run the archive Curveball sampler on the live reference and contrasts."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
import multiprocessing as mp
from time import perf_counter

import numpy as np

from .. import follow_null as null, follow_null_exploratory as exploratory, proximity
from ..follow_null_exploratory import enumeration_check
from ..pass1_state import peak_rss_bytes
from .sample import COHORT_CONTRASTS, CONTRASTS


def _inputs(network, users, scores, posts):
    pairs = sorted(scores)
    actors = np.asarray(pairs, dtype=np.int32).reshape(-1, 2)
    rows = users.searchsorted(actors).astype(np.int32)
    lookup = {pair: i for i, pair in enumerate(pairs)}
    cells = {}
    contrasts = CONTRASTS | COHORT_CONTRASTS
    for name, matched in posts.items():
        starts, indices = [0], []
        for reactions in matched.values():
            for layer in contrasts[name]:
                indices.extend(lookup[pair] for pair in reactions[layer])
                starts.append(len(indices))
        cells[name] = np.asarray(starts, dtype=np.int64), np.asarray(indices, dtype=np.int32)
    ordered, order = null._ordered_pairs(rows, network.offsets)
    percentile = null._score(network, network.links, ordered, order, proximity.MIN_BIN_PAIRS)
    np.testing.assert_array_equal(percentile, [scores[pair] for pair in pairs],
                                  err_msg="Observed Curveball scores differ from the proximity reference.")
    observed, _ = exploratory._gaps(percentile, cells, exploratory._weights(cells, len(pairs)))
    return rows, cells, observed


def _worker(network, pairs, cells, schedule, seed):
    if not isinstance(network, null._Network):
        network = exploratory._open_network(network)
    start = perf_counter()
    draws = exploratory._sample_chain(network, pairs, proximity.MIN_BIN_PAIRS, cells, schedule, seed, strict=False)
    return {"draws": draws, "elapsed_seconds": perf_counter() - start, "peak_rss_bytes": peak_rss_bytes()}


def _chains(network, pairs, cells, schedule, scratch, pilot):
    seeds = np.random.SeedSequence(schedule.seed).spawn(schedule.chains)
    if pilot:
        return [_worker(network, pairs, cells, schedule, seed) for seed in seeds]
    paths = exploratory._map_network(network, scratch)
    with ProcessPoolExecutor(max_workers=schedule.chains, mp_context=mp.get_context("spawn")) as pool:
        jobs = [pool.submit(_worker, paths, pairs, cells, schedule, seed) for seed in seeds]
        return [job.result() for job in jobs]


def run(network, users, scores, posts, scratch, *, pilot):
    schedule = replace(null._DEFAULT_SCHEDULE, draws=2) if pilot else null._DEFAULT_SCHEDULE
    rows, cells, observed = _inputs(network, users, scores, posts)
    enumeration = enumeration_check()
    chains = _chains(network, rows, cells, schedule, scratch, pilot)
    summaries = exploratory._summaries(chains, observed, schedule, enumeration)
    return {"configuration": asdict(schedule), "stationarity": null.STATIONARITY, "enumeration": enumeration,
            "reference_pairs": len(scores), "rows": len(network.self_columns), "columns": len(network.column_degrees),
            "edges": len(network.links), "chains": chains, "contrasts": summaries}
