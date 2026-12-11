"""Fixed-margin Curveball null for the follow-only RQ1 gap."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import multiprocessing as mp
from pathlib import Path
from time import perf_counter

import numba
import numpy as np
from numba import njit

from .analysis_freeze import require_follow_amendment
from .config import PROJECT_ROOT, load_paths
from .pass1_state import file_sha256, peak_rss_bytes, read_json, run_lock, write_json
from .results_manifest import generation_record


PRIMARY_SUPPORT = (11_984, 2_519)
STATIONARITY = (
    "For a fixed pair of rows, their shared items and the exclusive items pinned by the self-follow "
    "rule stay fixed. Both directions have the same movable pool and the same number of slots "
    "in each row, so they choose from the same uniform partitions. Uniform row selection therefore "
    "gives a symmetric kernel, and retaining the current partition gives a self-transition. The "
    "stationary law is uniform within the reachable component. With forbidden self-follows, "
    "reachability across all matrices with the given margins is not guaranteed. For example, "
    "the two orientations of a directed three-cycle on three degree-one rows cannot trade."
)


@dataclass(frozen=True)
class _Schedule:
    seed: int = 20261209
    chains: int = 4
    warmup_per_row: int = 20
    trades_per_row: int = 5
    draws: int = 250


_DEFAULT_SCHEDULE = _Schedule()


@dataclass(frozen=True)
class _Network:
    links: np.ndarray
    offsets: np.ndarray
    self_columns: np.ndarray
    column_degrees: np.ndarray


def _network(users, lists):
    offsets = np.r_[0, np.cumsum([len(row) for row in lists], dtype=np.int64)]
    columns, links = np.unique(np.concatenate(lists), return_inverse=True)
    own = columns.searchsorted(users)
    present = own < len(columns)
    present[present] = columns[own[present]] == users[present]
    own[~present] = -1
    return _Network(links.astype(np.int32), offsets, own.astype(np.int32), np.bincount(links))


@njit(cache=True, nogil=True)
def _advance(links, offsets, own, marks, pool, slots, rng, trades):
    rows = len(own)
    if rows < 2:
        return
    for _ in range(trades):
        a = rng.integers(0, rows)
        b = rng.integers(0, rows - 1)
        b += b >= a
        for i in range(offsets[a], offsets[a + 1]):
            marks[links[i]] = 1
        count = 0
        for j in range(offsets[b], offsets[b + 1]):
            item = links[j]
            if marks[item]:
                marks[item] = 2
            elif item != own[a]:
                pool[count], slots[count] = item, j
                count += 1
        right = count
        for i in range(offsets[a], offsets[a + 1]):
            item = links[i]
            if marks[item] == 1 and item != own[b]:
                pool[count], slots[count] = item, i
                count += 1
            marks[item] = 0
        if right == 0 or right == count:
            continue
        # Sample the smaller side without replacement. The complement fills the other row.
        if right <= count - right:
            for i in range(right):
                j = rng.integers(i, count)
                pool[i], pool[j] = pool[j], pool[i]
        else:
            for i in range(count - 1, right - 1, -1):
                j = rng.integers(0, i + 1)
                pool[i], pool[j] = pool[j], pool[i]
        for i in range(count):
            links[slots[i]] = pool[i]


@njit(cache=True, nogil=True)
def _inspect(links, original, offsets, row_degrees, column_degrees, own, track_overlap):
    rows_ok = len(links) == offsets[-1] and offsets[0] == 0
    observed_columns = np.zeros_like(column_degrees)
    seen = np.zeros(len(column_degrees), dtype=np.int32)
    no_self, binary, retained = True, True, 0
    if not rows_ok:
        return False, False, False, False, retained
    for row in range(len(own)):
        start, stop = offsets[row], offsets[row + 1]
        rows_ok &= stop - start == row_degrees[row]
        stamp = row + 1
        if track_overlap:
            for i in range(start, stop):
                seen[original[i]] = stamp
        for i in range(start, stop):
            item = links[i]
            if item < 0 or item >= len(column_degrees):
                return rows_ok, False, False, False, retained
            observed_columns[item] += 1
            no_self &= item != own[row]
            binary &= seen[item] != -stamp
            retained += seen[item] == stamp
            seen[item] = -stamp
    return rows_ok and binary, np.array_equal(observed_columns, column_degrees), no_self, binary, retained


def _ordered_pairs(pairs, offsets):
    degrees = np.diff(offsets)
    pairs = pairs.copy()
    swap = degrees[pairs[:, 0]] < degrees[pairs[:, 1]]
    pairs[swap] = pairs[swap, ::-1]
    return pairs, np.argsort(pairs[:, 0], kind="stable")


@njit(cache=True, nogil=True)
def _overlaps(links, offsets, own, columns, pairs, order):
    sizes = np.zeros((len(pairs), 2), dtype=np.int32)
    common = np.zeros(len(pairs), dtype=np.int32)
    seen = np.zeros(columns, dtype=np.int32)
    previous = -1
    for i in order:
        a, b = pairs[i]
        if a != previous:
            for j in range(offsets[a], offsets[a + 1]):
                seen[links[j]] = a + 1
            previous = a
        ab, ba, count = False, False, 0
        if own[b] >= 0:
            ab = seen[own[b]] == a + 1
        for j in range(offsets[b], offsets[b + 1]):
            item = links[j]
            count += seen[item] == a + 1
            ba |= item == own[a]
        sizes[i, 0] = offsets[a + 1] - offsets[a] - ab
        sizes[i, 1] = offsets[b + 1] - offsets[b] - ba
        common[i] = count
    return sizes, common


@njit(inline="always")
def _log_size(size):
    bit = -1
    while size:
        size >>= 1
        bit += 1
    return bit


@njit(cache=True, nogil=True)
def _percentiles(sizes, common, minimum, far=None):
    result = np.full(len(common), np.nan)
    if far is not None:
        far[:] = False
    valid = np.flatnonzero((sizes[:, 0] > 0) & (sizes[:, 1] > 0))
    if len(valid) < minimum:
        return result
    fine = np.empty((len(valid), 2), dtype=np.int32)
    side = 1
    for j, i in enumerate(valid):
        x = _log_size(min(sizes[i, 0], sizes[i, 1]))
        y = _log_size(max(sizes[i, 0], sizes[i, 1]))
        fine[j, 0], fine[j, 1] = x, y
        side = max(side, y + 1)
    pending = len(valid)
    width = 1
    groups = np.empty(len(valid), dtype=np.int32)
    reference = np.empty(len(valid), dtype=np.int32)
    while pending:
        counts = np.zeros(side * side, dtype=np.int32)
        needed = np.zeros(side * side, dtype=np.bool_)
        for j, i in enumerate(valid):
            key = (fine[j, 0] // width) * side + fine[j, 1] // width
            groups[j] = key
            counts[key] += 1
            needed[key] |= np.isnan(result[i])
        starts = np.empty(len(counts) + 1, dtype=np.int64)
        starts[0] = 0
        starts[1:] = counts.cumsum()
        cursor = starts[:-1].copy()
        for j, i in enumerate(valid):
            key = groups[j]
            reference[cursor[key]] = common[i]
            cursor[key] += 1
        for key in range(len(counts)):
            if needed[key] and counts[key] >= minimum:
                reference[starts[key]:starts[key + 1]].sort()
        for j, i in enumerate(valid):
            key = groups[j]
            if np.isnan(result[i]) and counts[key] >= minimum:
                group = reference[starts[key]:starts[key + 1]]
                rank = np.searchsorted(group, common[i], "left") + np.searchsorted(group, common[i], "right")
                result[i] = rank / (2 * counts[key])
                if far is not None:
                    # The median cut includes ties even when their midrank is above one half.
                    middle = counts[key] // 2
                    far[i] = 2 * common[i] <= group[(counts[key] - 1) // 2] + group[middle]
                pending -= 1
        width *= 2
    return result


def _score(network, links, pairs, order, minimum, far=None):
    sizes, common = _overlaps(links, network.offsets, network.self_columns,
                              len(network.column_degrees), pairs, order)
    return _percentiles(sizes, common, minimum, far)


@njit(cache=True, nogil=True)
def _weights(starts, indices, scored):
    weights = np.zeros(len(scored))
    posts = 0
    for i in range(0, len(starts) - 1, 2):
        start, middle, stop = starts[i:i + 3]
        replies = 0
        reposts = 0
        for j in range(start, middle):
            replies += scored[indices[j]]
        for j in range(middle, stop):
            reposts += scored[indices[j]]
        if replies and reposts:
            posts += 1
            for j in range(start, middle):
                pair = indices[j]
                if scored[pair]:
                    weights[pair] += 1 / replies
            for j in range(middle, stop):
                pair = indices[j]
                if scored[pair]:
                    weights[pair] -= 1 / reposts
    return weights / posts if posts else None


@njit(cache=True, nogil=True)
def _gap(percentiles, weights):
    if weights is None:
        return None
    total = 0.
    for p, w in zip(percentiles, weights):
        if not np.isnan(p):
            total += w * p
    return 100 * total


def _posts(by_layer, lookup):
    from .rq1 import post_reactions

    try:
        authors, reactions = post_reactions(by_layer)
    except ValueError:
        raise ValueError("Invalid target posts or conflicting post authors in the retained layers.") from None
    starts, indices, matched_authors = [0], [], set()
    for post in sorted(reactions):
        author = authors[post]
        cells = [sorted(lookup[a, author] for a in reactions[post].get(layer, ()) if (a, author) in lookup)
                 for layer in ("reply", "repost")]
        if all(cells):
            matched_authors.add(author)
            for cell in cells:
                indices.extend(cell)
                starts.append(len(indices))
    return (np.asarray(starts, dtype=np.int64), np.asarray(indices, dtype=np.int32)), (
        (len(starts) - 1) // 2, len(matched_authors))


def _load_inputs(paths, topic, project, pilot):
    from .analysis_inputs import parquet_rows, require_retained_interfaces
    from .follow_index import FollowIndex, private_directory
    from .proximity import MIN_BIN_PAIRS, require_proximity, retained_edges
    from .rq1 import LAYERS, cohort_variants, distinct_pairs, induce

    interactions, _, _, pass2_digest, _ = require_retained_interfaces(paths, topic, project=project)
    pair_file, receipt = require_proximity(paths, topic, project, pass2_digest)
    private = private_directory(paths, project)
    index = FollowIndex(private / "index")
    retained = retained_edges(interactions)
    cohort = cohort_variants(retained)["common"]
    layers = induce(retained, cohort)
    del retained
    cohort_pairs = set().union(*(distinct_pairs(layer) for layer in layers.values()))
    verified = {}
    for row in parquet_rows(pair_file, ("actor", "target_author", "overlap_percentile")):
        pair = row["actor"], row["target_author"]
        if pair in cohort_pairs:
            verified[pair] = row["overlap_percentile"]
    if verified.keys() != cohort_pairs or receipt["minimum_bin_pairs"] != MIN_BIN_PAIRS:
        raise ValueError("Verified proximity scores differ from the cohort pairs or minimum bin size.")
    users = np.asarray(sorted(cohort[LAYERS[0]]), dtype=np.uint32)
    positions = index.users.searchsorted(users)
    present = positions < len(index.users)
    present[present] = index.users[positions[present]] == users[present]
    users = users[present]
    if len(users) < 2:
        raise ValueError("The follow null requires at least two cohort accounts with followees.")
    network = _network(users, [index.outgoing(pos) for pos in positions[present]])
    rows = {int(user): i for i, user in enumerate(users)}
    scored = sorted(pair for pair, percentile in verified.items() if percentile is not None)
    pairs = np.asarray([(rows[a], rows[b]) for a, b in scored], dtype=np.int32).reshape(-1, 2)
    provenance = {key: receipt[key] for key in ("index_manifest_sha256", "pairs_sha256", "pass2_manifest_sha256")}
    inputs = network, pairs, MIN_BIN_PAIRS, private / topic / "follow_null"
    if pilot:
        return inputs, None
    posts, support = _posts(layers, {pair: i for i, pair in enumerate(scored)})
    if topic == "israel_palestine" and support != PRIMARY_SUPPORT:
        raise ValueError(f"Expected {PRIMARY_SUPPORT[0]} tier (a) posts and {PRIMARY_SUPPORT[1]} authors, "
                         f"found {support[0]} posts and {support[1]} authors.")
    primary = np.asarray([verified[pair] for pair in scored], dtype=float)
    return inputs, (posts, support, primary, len(cohort_pairs) - len(scored), provenance)


def _checkpoint_key(network, pairs, minimum, posts, schedule):
    version = file_sha256(Path(__file__))
    state = sha256(repr((schedule, minimum, np.__version__, numba.__version__, version)).encode())
    for array in (network.links, network.offsets, network.self_columns, network.column_degrees, pairs, *posts):
        state.update(repr((array.shape, array.dtype.str)).encode())
        state.update(memoryview(array).cast("B") if array.size else b"")
    return state.hexdigest()


def _sample_chain(network, pairs, minimum, posts, weights, schedule, seed, checkpoint, key):
    start = perf_counter()
    saved = read_json(checkpoint) if checkpoint and checkpoint.is_file() else None
    if saved and saved["key"] != key:
        raise ValueError("Follow null checkpoint differs from the current inputs, code or schedule.")
    draws = saved["draws"] if saved else []
    original, offsets, own = network.links, network.offsets, network.self_columns
    row_degrees = np.diff(offsets)
    links = original.copy()
    rng = np.random.default_rng(seed)
    marks = np.zeros(len(network.column_degrees), dtype=np.uint8)
    pool = np.empty(2 * row_degrees.max(), dtype=np.int32)
    slots = np.empty(len(pool), dtype=np.int64)
    pairs, order = _ordered_pairs(pairs, offsets)
    warmup = len(own) * schedule.warmup_per_row
    between = len(own) * schedule.trades_per_row
    warmup_seconds = saved["warmup_seconds"] if saved else None
    replay_seconds = 0.
    if len(draws) < schedule.draws and (not draws or all(draws[-1]["checks"].values())):
        tick = perf_counter()
        # Replay proposals only. The seed and draw count restore both the matrix and RNG state.
        _advance(links, offsets, own, marks, pool, slots, rng, warmup + between * len(draws))
        if saved:
            replay_seconds = perf_counter() - tick
        else:
            warmup_seconds = perf_counter() - tick
        for i in range(len(draws), schedule.draws):
            tick = perf_counter()
            _advance(links, offsets, own, marks, pool, slots, rng, between)
            traded = perf_counter()
            row_ok, column_ok, no_self, binary, kept = _inspect(
                links, original, offsets, row_degrees, network.column_degrees, own, posts is not None)
            checks = {"row_sums": row_ok, "column_sums": column_ok, "no_self_follow": no_self, "binary": binary}
            checked = perf_counter()
            percentile = _score(network, links, pairs, order, minimum) if all(checks.values()) else None
            draw = {"trades": warmup + between * (i + 1), "checks": checks,
                    "seconds": {"trade": traded - tick, "checks": checked - traded,
                                "score": perf_counter() - checked}}
            if posts is not None:
                tick = perf_counter()
                scored = None if percentile is None else ~np.isnan(percentile)
                undefined = None if scored is None else len(scored) - int(scored.sum())
                current = _weights(*posts, scored) if undefined else weights
                draw.update(gap=_gap(percentile, current) if scored is not None else None,
                            undefined_pairs=undefined, original_links_kept=kept / len(original))
                draw["seconds"]["gap"] = perf_counter() - tick
            draws.append(draw)
            if checkpoint:
                write_json(checkpoint, {"key": key, "draws": draws, "warmup_seconds": warmup_seconds})
            if not all(checks.values()):
                break
    return {"draws": draws, "warmup_trades": warmup, "warmup_seconds": warmup_seconds,
            "replay_seconds": replay_seconds, "elapsed_seconds": perf_counter() - start,
            "peak_rss_bytes": peak_rss_bytes()}


def _worker(network, pairs, minimum, posts, weights, schedule, seed, checkpoint, key):
    arguments = network, pairs, minimum, posts, weights, schedule, seed, checkpoint, key
    if checkpoint is None:
        return _sample_chain(*arguments)
    with run_lock(checkpoint.parent):
        return _sample_chain(*arguments)


def _chains(network, pairs, minimum, posts, weights, schedule, directory):
    seeds = np.random.SeedSequence(schedule.seed).spawn(schedule.chains)
    key = _checkpoint_key(network, pairs, minimum, posts, schedule) if posts is not None else None
    with ProcessPoolExecutor(max_workers=schedule.chains, mp_context=mp.get_context("spawn"),
                             max_tasks_per_child=1) as pool:
        jobs = [pool.submit(_worker, network, pairs, minimum, posts, weights, schedule, seed,
                            directory / f"chain_{i}/draws.json" if key else None, f"{key}:{i}" if key else None)
                for i, seed in enumerate(seeds)]
        return [{"chain": i, **job.result()} for i, job in enumerate(jobs)]


def _tail_probability(values, observed, mean):
    extreme = np.count_nonzero(np.abs(values - mean) >= abs(observed - mean))
    return (1 + int(extreme)) / (1 + values.size)


def _summarize(chains, observed, schedule):
    from .null_reporting import _ess, _rhat

    gaps = [[draw["gap"] for draw in chain["draws"]] for chain in chains]
    available = np.array([gap for chain in gaps for gap in chain if gap is not None])
    checks = {key: all(draw["checks"][key] for chain in chains for draw in chain["draws"])
              for key in ("row_sums", "column_sums", "no_self_follow", "binary")}
    complete = all(len(chain) == schedule.draws and None not in chain for chain in gaps)
    values = np.array(gaps) if complete else available
    rhat, ess = (_rhat(values), _ess(values)) if complete else (None, None)
    reasons = []
    if not all(checks.values()):
        reasons.append("A draw failed a network invariant check.")
    if not complete:
        reasons.append("At least one planned draw has no gap.")
    if observed is None:
        reasons.append("The observed cohort-reference gap is undefined.")
    if rhat is None or rhat > 1.05:
        reasons.append("Split R-hat is unavailable or exceeds 1.05.")
    if ess is None or ess < 400:
        reasons.append("Effective sample size is unavailable or below 400.")
    mean = float(available.mean()) if available.size else None
    interval = np.quantile(available, [.025, .975], method="inverted_cdf").tolist() if available.size else None
    return {"observed_gap": observed, "null_mean": mean, "null_interval_95": interval,
            "tail_probability": None if reasons else _tail_probability(values, observed, mean),
            "rhat": rhat, "ess": ess, "validated": not reasons, "validation_reasons": reasons, "checks": checks}


def run_follow_null(topic, *, project=PROJECT_ROOT, pilot=False):
    start = perf_counter()
    if not pilot:
        plan = (project / "analysis_plan.md").read_bytes()
        require_follow_amendment(plan.decode("utf-8-sig"))
    inputs, statistic = _load_inputs(load_paths(project), topic, project, pilot)
    network, pairs, minimum, directory = inputs
    schedule = replace(_DEFAULT_SCHEDULE, draws=2) if pilot else _DEFAULT_SCHEDULE
    input_seconds = perf_counter() - start
    report = {}
    posts = weights = observed = None
    if statistic is not None:
        posts, support, primary, excluded, provenance = statistic
        ordered, order = _ordered_pairs(pairs, network.offsets)
        percentile = _score(network, network.links, ordered, order, minimum)
        weights = _weights(*posts, np.ones(len(pairs), dtype=bool))
        scored = ~np.isnan(percentile)
        observed = _gap(percentile, _weights(*posts, scored) if not scored.all() else weights)
        report = {"topic": topic, "configuration": asdict(schedule), "units": "percentile points",
                  "primary_gap_all_retained_reference": _gap(primary, weights), "tier_a_posts": support[0],
                  "tier_a_authors": support[1], "reference_pairs": len(pairs),
                  "pairs_excluded_in_observed_network": excluded,
                  "observed_cohort_reference_undefined_pairs": len(scored) - int(scored.sum()),
                  "stationarity": STATIONARITY,
                  "generation": generation_record(project, f"python -m wtad follow-null --topic {topic}",
                                                  config_names=("pass2.toml",), plan_sha256=sha256(plan).hexdigest(),
                                                  follow_null_sha256=file_sha256(Path(__file__)), **provenance)}
    with run_lock(directory):
        chains = _chains(network, pairs, minimum, posts, weights, schedule, directory)
        report.update(chains=chains, input_seconds=input_seconds, elapsed_seconds=perf_counter() - start,
                      peak_rss_upper_bound_bytes=peak_rss_bytes() + sum(c["peak_rss_bytes"] for c in chains))
        if not pilot:
            report.update(_summarize(chains, observed, schedule))
        destination = project / "results" / f"follow_null_{topic}.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        write_json(destination, report)
    return destination
