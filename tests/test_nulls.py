"""Exact and synthetic checks for gate G1."""

from collections import Counter
from dataclasses import replace
from fractions import Fraction
from functools import cache
from itertools import combinations, permutations, product
from math import factorial, prod
from random import Random

import numpy as np
import pytest
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.stats import chisquare

from wtad.null_config import NullStream, load_nulls, null_rng
from wtad.null_diagnostics import synthetic_graph
from wtad.null_reporting import summarize_layer
from wtad.nulls import (
    DirectedGraph, NullDraw, sample_event_null, sample_pair_null, stub_crossing_share,
)


SETTINGS = load_nulls()
VALIDATION = SETTINGS.validation
CYCLE = ((0, 1), (1, 2), (2, 0))
FOUR = ((0, 1), (1, 2), (2, 3), (3, 0))
HUB = ((0, 1), (0, 2), (0, 3), (0, 4), (1, 0), (2, 0), (3, 1), (4, 2))
# The cut from nodes 0–2 to 3–6 is saturated. The triangle and the two switches
# on the right can vary independently, leaving two swap-only components.
REDUCIBLE = CYCLE + tuple(product(range(3), range(3, 7))) + ((3, 5), (4, 6))
REPEATED = ((0, 1), (0, 2), (1, 0), (1, 0), (2, 3))


def _graph(arcs, sides):
    return DirectedGraph(arcs, sides, tuple(100 + 7 * i for i in range(len(sides))))


def _state(arcs):
    return tuple(sorted(map(tuple, arcs)))


def _degrees(graph):
    return tuple(np.bincount(endpoints, minlength=len(graph.node_ids)) for endpoints in graph.arcs.T)


def _share(state, sides):
    return sum(sides[a] != sides[b] for a, b in state) / len(state)


def _assert_snapshot(draw, original, degrees, *, simple):
    graph = draw.graph
    assert graph.node_ids == original.node_ids
    np.testing.assert_array_equal(graph.side_codes, original.side_codes)
    arc_state = _state(graph.arcs)
    assert all(a != b for a, b in arc_state)
    assert len(arc_state) == len(original.arcs)
    if simple:
        assert len(set(arc_state)) == len(arc_state)
    np.testing.assert_array_equal(_degrees(graph), degrees)
    counts = np.zeros((2, 2), dtype=int)
    np.add.at(counts, tuple(graph.side_codes[graph.arcs].T), 1)
    assert draw.cells == tuple(counts.ravel())
    assert draw.cross_share == _share(arc_state, original.side_codes)
    if draw.overlap is not None:
        assert draw.overlap == len(set(arc_state) & set(map(tuple, original.arcs))) / len(arc_state)
    return arc_state


def _simple_realizations(graph):
    out_degree, in_degree = _degrees(graph)
    nodes = range(len(out_degree))
    choices = [list(combinations((b for b in nodes if b != a), d))
               for a, d in enumerate(out_degree)]
    return [
        tuple((a, b) for a, heads in enumerate(rows) for b in heads)
        for rows in product(*choices)
        if [sum(heads.count(b) for heads in rows) for b in nodes] == list(in_degree)
    ]


def _pair_kernel(states, triangle_probability):
    """Enumerate each ordered arc choice and include every rejected move on the diagonal."""
    triangle = Fraction(str(triangle_probability))
    kernel = {}
    for state in states:
        arcs = set(state)
        m = len(arcs)
        row = Counter()
        for first, second in product(state, repeat=2):
            (a, b), (c, d) = first, second
            switch = {(a, d), (c, b)}
            target = arcs
            if a != d and c != b and switch.isdisjoint(arcs):
                target = (arcs - {first, second}) | switch
            row[tuple(sorted(target))] += (1 - triangle) / (m * m)
        for a, b in state:
            second_arcs = [arc for arc in state if arc[0] == b]
            if not second_arcs:
                row[state] += triangle / m
            for _, c in second_arcs:
                reversal = {(a, c), (b, a), (c, b)}
                target = arcs
                if c != a and (c, a) in arcs and reversal.isdisjoint(arcs):
                    target = (arcs - {(a, b), (b, c), (c, a)}) | reversal
                row[tuple(sorted(target))] += triangle / (m * len(second_arcs))
        assert sum(row.values()) == 1
        assert set(row) <= set(states)
        kernel[state] = row
    for a, b in product(states, repeat=2):
        assert kernel[a][b] == kernel[b][a]
    return np.array([[float(kernel[a][b]) for b in states] for a in states])


@cache
def _stub_permutations(n):
    return np.array(list(permutations(range(n))), dtype=np.int64)


def _event_switch_kernel(tails, heads, cycle_probability):
    """Return legal labelled orders and integer kernel weights with a common denominator."""
    n = len(tails)
    tails_array, heads_array = np.array(tails), np.array(heads)
    orders = _stub_permutations(n)
    orders = orders[np.all(tails_array != heads_array[orders], axis=1)]
    cycle = Fraction(str(cycle_probability))
    denominator = cycle.denominator * n**3

    # Use base-n codes to look up proposals in the lexicographically sorted orders.
    place_values = n ** np.arange(n - 1, -1, -1, dtype=np.int64)
    codes = orders @ place_values
    assigned_heads = heads_array[orders.T]
    rows, columns, weights = [], [], []
    accepted_weight = np.zeros(len(orders), dtype=np.int64)
    for size, weight in ((2, 2 * (cycle.denominator - cycle.numerator) * n),
                         (3, 3 * cycle.numerator)):
        if weight == 0:
            continue
        # Two orders give each swap. Three orders give each orientation of a rotation.
        for slots in combinations(range(n), size):
            orientations = (slots,) if size == 2 else (slots, slots[::-1])
            for orientation in orientations:
                old_slots = np.array(orientation)
                new_slots = np.roll(old_slots, -1)
                legal = np.all(tails_array[old_slots, None] != assigned_heads[new_slots], axis=0)
                source = np.flatnonzero(legal)
                target_codes = codes[source] + orders[np.ix_(source, new_slots)] @ (
                    place_values[old_slots] - place_values[new_slots]
                )
                target = np.searchsorted(codes, target_codes)
                np.testing.assert_array_equal(codes[target], target_codes)
                rows.append(source)
                columns.append(target)
                weights.append(np.full(len(source), weight, dtype=np.int64))
                accepted_weight[source] += weight

    # Invalid moves and choices with repeated slots stay on the diagonal.
    diagonal = np.arange(len(orders))
    counts = csr_matrix((np.concatenate([*weights, denominator - accepted_weight]),
                         (np.concatenate([*rows, diagonal]), np.concatenate([*columns, diagonal]))),
                        shape=(len(orders), len(orders)))
    context = f"{tails=}, {heads=}, {len(orders)} legal matchings"
    assert np.all(counts.data > 0), context
    assert np.all(np.asarray(counts.sum(axis=1)).ravel() == denominator), context
    assert (counts != counts.T).nnz == 0, context
    return orders, counts, denominator


def _event_thinned_error(kernel, representatives, steps):
    # For even steps 2*k, P**(2*k) - U = (P**k - U)**2 is positive semidefinite.
    # Its largest absolute entry is a diagonal, given by a squared column norm.
    assert steps % 2 == 0
    centered = np.full((kernel.shape[0], len(representatives)), -1 / kernel.shape[0])
    centered[representatives, np.arange(len(representatives))] += 1
    for _ in range(steps // 2):
        centered = kernel @ centered
    return np.max(np.square(centered).sum(axis=0))


def _check_distribution(draws, graph, weights, *, simple, method=None):
    realized = Counter()
    degrees = _degrees(graph)
    for draw in draws:
        state = _assert_snapshot(draw, graph, degrees, simple=simple)
        realized[state] += 1
    assert set(realized) <= set(weights)
    total = sum(realized.values())
    probabilities = np.array(list(weights.values()), dtype=float) / sum(weights.values())
    expected = total * probabilities
    assert expected.min() >= 5
    frequencies = [realized[state] for state in weights]
    p_value = chisquare(frequencies, expected).pvalue
    shares = np.array([_share(state, graph.side_codes) for state in weights])
    exact_mean = shares @ probabilities
    sampled_mean = shares @ frequencies / total
    variance = ((shares - exact_mean) ** 2) @ probabilities
    tolerance = max(1e-12, VALIDATION.exact_mean_se_multiplier * np.sqrt(variance / total))
    prefix = f"{method}: " if method else ""
    print(f"{prefix}states={len(weights)} visited={len(realized)} draws={total} p={p_value:.8g} "
          f"exact_mean={exact_mean:.8f} sampled_mean={sampled_mean:.8f} tolerance={tolerance:.8f}")
    return p_value, sampled_mean, exact_mean, tolerance, len(realized)


@pytest.mark.slow
@pytest.mark.parametrize(("arcs", "sides", "state_count", "reducible"), [
    (CYCLE, (0, 0, 1), 2, False),
    (FOUR, (0, 0, 1, 1), 9, False),
    (HUB, (0, 0, 1, 0, 1), 7, False),
    (REDUCIBLE, (0, 0, 1, 0, 1, 0, 1), 4, True),
], ids=("cycle", "four", "hub", "swap-reducible"))
def test_pair_exact_states_symmetry_and_mean(arcs, sides, state_count, reducible):
    graph = _graph(arcs, sides)
    states = _simple_realizations(graph)
    assert len(states) == state_count
    # Start from a deliberately supplied realization, with exact thinning
    # checked against the stationary law before applying Pearson's test.
    sweeps = VALIDATION.pair_reducible_thin_sweeps if reducible else VALIDATION.pair_thin_sweeps
    pair = replace(SETTINGS.pair, thin_sweeps=sweeps, samples_per_chain=VALIDATION.exact_draws_per_chain)
    kernel = _pair_kernel(states, pair.triangle_probability)
    thinned = np.linalg.matrix_power(kernel, sweeps * len(arcs))
    max_error = np.max(np.abs(thinned - 1 / state_count))
    assert max_error < VALIDATION.exact_mixing_tolerance
    print(f"max thinned-kernel error={max_error:.3g}")
    weights = dict.fromkeys(states, 1)
    draws = sample_pair_null(graph, replace(SETTINGS, pair=pair), save_graphs=True)
    p_value, mean, exact, tolerance, visited = _check_distribution(draws, graph, weights, simple=True)
    assert p_value > VALIDATION.alpha
    assert abs(mean - exact) <= tolerance
    assert visited == state_count
    if arcs == CYCLE or reducible:
        swap_kernel = _pair_kernel(states, 0)
        if arcs == CYCLE:
            np.testing.assert_array_equal(swap_kernel, np.eye(2))
        else:
            start = states.index(_state(arcs))
            assert np.count_nonzero(swap_kernel[start]) == 2
        swap_only = replace(pair, triangle_probability=0, thin_sweeps=VALIDATION.pair_thin_sweeps)
        draws = sample_pair_null(graph, replace(SETTINGS, pair=swap_only), save_graphs=True)
        p_value, _, _, _, visited = _check_distribution(draws, graph, weights, simple=True)
        assert p_value < VALIDATION.alpha
        assert visited == state_count // 2


@pytest.mark.slow
@pytest.mark.parametrize(("arcs", "sides"), [
    (CYCLE, (0, 0, 1)), (FOUR, (0, 0, 1, 1)),
    (HUB, (0, 0, 1, 0, 1)), (REPEATED, (0, 0, 1, 1)),
], ids=("cycle", "four", "hub", "repeated-stubs"))
def test_event_exact_stub_weights_and_mean(arcs, sides):
    graph = _graph(arcs, sides)
    tails, heads = zip(*arcs)
    # Equal endpoint values occur in several permutations of the labeled stubs.
    weights = Counter(_state(zip(tails, assigned)) for assigned in permutations(heads)
                      if all(a != b for a, b in zip(tails, assigned)))
    if arcs == REPEATED:
        assert len(set(weights.values())) > 1
    # Check the multiplicity formula against the enumerated labeled matchings.
    out_degree, in_degree = _degrees(graph)
    fixed_factor = prod(factorial(d) for d in np.r_[out_degree, in_degree])
    for state, count in weights.items():
        assert count * prod(factorial(d) for d in Counter(state).values()) == fixed_factor
    event = replace(SETTINGS.event, samples_per_chain=VALIDATION.exact_draws_per_chain)
    draws = list(sample_event_null(graph, replace(SETTINGS, event=event), save_graphs=True))
    assert any(draw.proposals > event.samples_per_chain for draw in draws)
    p_value, mean, exact, tolerance, visited = _check_distribution(
        draws, graph, weights, simple=False, method="event rejection",
    )
    assert p_value > VALIDATION.alpha
    assert abs(mean - exact) <= tolerance
    assert visited == len(weights)

    event = replace(event, switch_thin_sweeps=320)
    orders, counts, denominator = _event_switch_kernel(tails, heads, event.cycle_probability)
    # Relabelling stubs at the same node preserves the kernel. It takes any
    # matching to any other with the same multigraph, so one diagonal per graph suffices.
    representatives = {_state(zip(tails, assigned)): i
                       for i, assigned in enumerate(np.asarray(heads)[orders])}
    assert set(representatives) == set(weights)
    assert len(orders) == sum(weights.values())
    error = _event_thinned_error(counts / denominator, list(representatives.values()),
                                 event.switch_thin_sweeps * len(tails))
    print(f"event switch kernel: {len(orders)} legal stub matchings, exact symmetry and row sums, "
          f"max thinned-kernel error={error:.3g}")
    assert error < VALIDATION.exact_mixing_tolerance
    draws = sample_event_null(graph, replace(SETTINGS, event=event), save_graphs=True, method="switch")
    p_value, mean, exact, tolerance, visited = _check_distribution(
        draws, graph, weights, simple=False, method="event switch",
    )
    assert p_value > VALIDATION.alpha
    assert abs(mean - exact) <= tolerance
    assert visited == len(weights)


def test_event_switch_rotation_connects_smallest_swap_only_counterexample():
    tails, heads = zip(*CYCLE)
    orders, swaps, denominator = _event_switch_kernel(tails, heads, 0)
    assert {_state(zip(tails, assigned)) for assigned in np.asarray(heads)[orders]} == {
        CYCLE, _state((b, a) for a, b in CYCLE),
    }
    np.testing.assert_array_equal(swaps.toarray(), denominator * np.eye(2, dtype=np.int64))
    _, switches, _ = _event_switch_kernel(tails, heads, SETTINGS.event.cycle_probability)
    assert switches[0, 1] > 0 and switches[1, 0] > 0


def _random_event_stub_cases(rng, n):
    seen = set()
    for kind in ("shared endpoints", "hub", "infeasible hub"):
        added = 0
        while added < 20:
            others = range(1, 5)
            if kind == "shared endpoints":
                tails = [0, 0, 1] + rng.choices(range(5), k=n - 3)
                heads = [0, 0, 1] + rng.choices(range(5), k=n - 3)
            else:
                hub_out = rng.randint(n // 2 + 1, n - 1)
                hub_in = n - hub_out + 1 if kind == "infeasible hub" else 1
                tails = [0] * hub_out + rng.choices(others, k=n - hub_out)
                heads = [0] * hub_in + rng.choices(others, k=n - hub_in)
            rng.shuffle(tails)
            rng.shuffle(heads)
            case = tuple(tails), tuple(heads)
            if case not in seen:
                seen.add(case)
                added += 1
                yield kind, *case


@pytest.mark.slow
def test_event_switch_randomized_irreducibility_audit():
    seed = 70502
    rng = Random(seed)
    # A repeated label gives interchangeable stubs and hence multiple matchings.
    # With distinct labels on both sides, extend the forbidden pairs to a bijection.
    # Its two opposite cyclic shifts are legal and distinct for n >= 3.
    cases = [("singleton control", (0, 1), (0, 1))]
    for n in range(4, 9):
        cases.extend(_random_event_stub_cases(rng, n))

    totals = Counter()
    largest = 0
    for kind, tails, heads in cases:
        orders, counts, _ = _event_switch_kernel(tails, heads, SETTINGS.event.cycle_probability)
        size = len(orders)
        context = f"{seed=}, {kind=}, events={len(tails)}, {tails=}, {heads=}, {size=}"
        if kind == "singleton control":
            assert size == 1, context
        if kind == "infeasible hub":
            assert size == 0, context
        totals["empty" if size == 0 else "singleton" if size == 1 else "nontrivial"] += 1
        largest = max(largest, size)
        if size:
            classes, labels = connected_components(counts, directed=True, connection="strong")
            assert classes == 1, f"Reducible event kernel: {context}, class sizes={np.bincount(labels)}"
            assert np.any(counts.diagonal() > 0), f"No self-transition: {context}"

    assert totals["empty"] >= 100 and totals["singleton"] == 1 and totals["nontrivial"] > 0
    print(f"event switch audit: {seed=}, {len(cases) - 1} random configurations (4-8 events), "
          f"1 singleton control (2 events), empty={totals['empty']}, singleton={totals['singleton']}, "
          f"nontrivial={totals['nontrivial']}, largest={largest}, failures=0")


@pytest.mark.slow
def test_pair_and_event_saved_graphs_on_medium_synthetic_layers(tmp_path):
    rng = null_rng(SETTINGS.seed, NullStream.SYNTHETIC, 1)
    pair_graph = synthetic_graph(1024, 4000, rng, SETTINGS.diagnostics)
    arcs = rng.integers(0, 1024, size=(1250, 2))
    event_graph = DirectedGraph(arcs[arcs[:, 0] != arcs[:, 1]], pair_graph.side_codes)
    pair = replace(SETTINGS.pair, warmup_sweeps=2, thin_sweeps=3, samples_per_chain=6)
    event = replace(SETTINGS.event, samples_per_chain=6)
    settings = replace(SETTINGS, pair=pair, event=event)
    for simple, graph, sampler in ((True, pair_graph, sample_pair_null),
                                   (False, event_graph, sample_event_null)):
        options = {"include_warmup": True, "track_overlap": True} if simple else {}
        draws = list(sampler(graph, settings, save_graphs=True, **options))
        degrees = _degrees(graph)
        for draw in draws:
            _assert_snapshot(draw, graph, degrees, simple=simple)
        if simple:
            retained = [draw for draw in draws if not draw.warmup and draw.chain == 0]
            m = len(graph.arcs)
            assert [draw.proposals for draw in retained] == [(2 + 3 * i) * m for i in range(1, 7)]
            assert all(sum(draw.move_proposed) == draw.proposals for draw in draws)
            assert all(sum(draw.move_accepted) < draw.proposals for draw in retained)
            chain_starts = [draw for draw in draws if not draw.warmup and draw.proposals == 5 * m]
            assert len({_state(draw.graph.arcs) for draw in chain_starts}) == pair.chains
        path = tmp_path / f"{simple}.npz"
        draws[-1].graph.save(path)
        with np.load(path, allow_pickle=False) as saved:
            np.testing.assert_array_equal(saved["arcs"], draws[-1].graph.arcs)
            np.testing.assert_array_equal(saved["side_codes"], graph.side_codes)
            assert tuple(map(int, saved["node_ids"])) == graph.node_ids


def test_stub_benchmark_and_loop_free_sparse_mean():
    expected = stub_crossing_share(0.8, 0.9)
    assert expected == pytest.approx(0.26)
    m = VALIDATION.event_benchmark_arcs
    overlap = VALIDATION.event_benchmark_overlapping_nodes
    out_a, in_a = 8 * m // 10, 9 * m // 10
    nodes_a = out_a + in_a - overlap
    tails = np.r_[np.arange(out_a), np.arange(nodes_a, nodes_a + m - out_a)]
    incoming = np.r_[np.arange(overlap), np.arange(out_a, nodes_a),
                     np.arange(nodes_a + m - out_a, nodes_a + 2 * m - out_a - in_a)]
    sides = np.r_[np.zeros(nodes_a, dtype=int), np.ones(2 * m - out_a - in_a, dtype=int)]
    graph = DirectedGraph(np.column_stack((tails, np.roll(incoming, -overlap))), sides)
    event = replace(SETTINGS.event, samples_per_chain=VALIDATION.event_benchmark_draws_per_chain)
    draws = list(sample_event_null(graph, replace(SETTINGS, event=event)))
    mean = np.mean([draw.cross_share for draw in draws])
    attempts = sum(max(draw.proposals for draw in draws if draw.chain == chain)
                   for chain in range(event.chains))
    # Unrestricted AA is hypergeometric. A union bound on loop probability and
    # Cauchy-Schwarz bound the shift in its associated crossing share.
    loop_bound = overlap / m
    sd = 2 / m * np.sqrt(in_a * (out_a / m) * (1 - out_a / m) * (m - in_a) / (m - 1))
    shift_bound = sd * np.sqrt(loop_bound / (1 - loop_bound))
    tolerance = VALIDATION.event_benchmark_tolerance
    assert shift_bound + VALIDATION.exact_mean_se_multiplier * sd / np.sqrt(
        (1 - loop_bound) * len(draws)) < tolerance
    assert len(draws) < attempts
    assert abs(mean - expected) <= tolerance
    print(f"arcs={m} draws={len(draws)} attempts={attempts} mean={mean:.8f} "
          f"benchmark={expected:.8f} tolerance={tolerance:.8f} shift_bound={shift_bound:.8f}")


def test_layer_reporting_and_calibration():
    rng = null_rng(SETTINGS.seed, NullStream.SYNTHETIC, 2)
    values = rng.binomial(100, 0.4, size=(4, 512))
    draws = [NullDraw(i, j, (100 - v, v, 0, 0))
             for i, chain in enumerate(values) for j, v in enumerate(chain)]
    reported = summarize_layer("reply", 0.30, draws)
    pooled = values / 100
    assert reported["null_mean"] == pooled.mean()
    assert reported["difference_pp"] == pytest.approx(100 * (0.30 - pooled.mean()))
    assert reported["interval_status"] == "calibrated"
    assert reported["null_interval"] == np.quantile(pooled, [0.025, 0.975], method="inverted_cdf").tolist()
    count = np.count_nonzero(np.abs(pooled - pooled.mean()) >= abs(0.30 - pooled.mean()) - 1e-15)
    assert reported["tail_probability"] == (count + 1) / (values.size + 1)
    assert reported["tail_mcse"] > 0
    high_rhat = [NullDraw(i, j, (100 - v, v, 0, 0))
                 for i, chain in enumerate(values) for j, v in enumerate(chain + i * 10)]
    flagged = summarize_layer("reply", 0.30, high_rhat)
    assert flagged["rhat"] > SETTINGS.diagnostics.max_rhat
    assert flagged["interval_status"] == "uncalibrated"
    assert flagged["null_interval"] is None
    few = [draw for draw in draws if draw.proposals < 32]
    flagged = summarize_layer("reply", 0.30, few)
    assert flagged["ess"] < SETTINGS.diagnostics.min_ess
    assert flagged["interval_status"] == "uncalibrated"
    assert flagged["null_interval"] is None


@pytest.mark.slow
def test_observed_node_indexing_input_validation_and_empty_layers():
    graph = DirectedGraph.from_labeled_arcs([(400, 200), (200, 300)],
                                            {400: "A", 200: "B", 300: "B", 500: "A"})
    assert graph.node_ids == (400, 200, 300, 500)
    assert graph.cells == (0, 1, 0, 1)
    with pytest.raises(ValueError, match="Self-loops"):
        DirectedGraph([(0, 0)], [0])
    with pytest.raises(ValueError, match="simple graph"):
        next(sample_pair_null(DirectedGraph(REPEATED, [0, 0, 1, 1])))
    empty = DirectedGraph([], [0, 1])
    for sampler in (sample_pair_null, sample_event_null):
        settings = replace(SETTINGS, pair=replace(SETTINGS.pair, samples_per_chain=1),
                           event=replace(SETTINGS.event, samples_per_chain=1))
        draws = list(sampler(empty, settings, save_graphs=True))
        assert all(draw.cross_share is None for draw in draws)
        assert all(draw.graph.node_ids == empty.node_ids for draw in draws)
        assert summarize_layer("empty", empty.cross_share, draws)["interval_status"] == "undefined"
