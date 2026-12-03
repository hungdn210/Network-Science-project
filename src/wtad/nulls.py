"""Pair- and event-level fixed-margin null models for two-sided directed layers."""

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numba import njit, types
from numba.typed import Dict
from numpy.typing import NDArray

from .null_config import NullSettings, NullStream, load_nulls, null_rng


@dataclass(frozen=True)
class DirectedGraph:
    """Arcs index the fixed node set. Side codes 0 and 1 stand for A and B."""

    arcs: NDArray[np.int64]
    side_codes: NDArray[np.uint8]
    node_ids: tuple[int, ...] | None = None

    def __post_init__(self):
        arcs = np.asarray(self.arcs)
        sides = np.asarray(self.side_codes)
        if arcs.shape == (0,):
            arcs = arcs.reshape(0, 2).astype(np.int64)
        if arcs.ndim != 2 or arcs.shape[1] != 2 or arcs.dtype.kind not in "iu":
            raise ValueError("Arcs must be an m-by-2 array of integer node positions")
        if sides.ndim != 1 or not np.isin(sides, (0, 1)).all():
            raise ValueError("Each node must have a fixed A (0) or B (1) side")
        if arcs.size and (arcs.min() < 0 or arcs.max() >= len(sides)):
            raise ValueError("Arc endpoints must belong to the node set")
        if np.any(arcs[:, 0] == arcs[:, 1]):
            raise ValueError("Self-loops are forbidden")
        nodes = tuple(range(len(sides))) if self.node_ids is None else tuple(self.node_ids)
        if len(nodes) != len(sides) or len(set(nodes)) != len(nodes):
            raise ValueError("Supply one unique ID per node")
        arcs = np.array(arcs, dtype=np.int64, copy=True, order="C")
        sides = np.array(sides, dtype=np.uint8, copy=True)
        arcs.setflags(write=False)
        sides.setflags(write=False)
        object.__setattr__(self, "arcs", arcs)
        object.__setattr__(self, "side_codes", sides)
        object.__setattr__(self, "node_ids", nodes)

    @classmethod
    def from_labeled_arcs(cls, arcs: Iterable[tuple[int, int]], sides: Mapping[int, str]):
        """Encode eligible arcs and the complete A/B side mapping, including isolates."""
        nodes = tuple(sides)
        positions = {node: index for index, node in enumerate(nodes)}
        codes = {"A": 0, "B": 1}
        try:
            return cls([(positions[a], positions[b]) for a, b in arcs],
                       [codes[sides[node]] for node in nodes], nodes)
        except KeyError as error:
            raise ValueError(f"Unknown endpoint or side: {error}") from error

    @property
    def cells(self) -> tuple[int, int, int, int]:
        """Return AA, AB, BA, BB in row-major order."""
        return _cells(self.arcs[:, 0], self.arcs[:, 1], self.side_codes)

    @property
    def cross_share(self) -> float | None:
        return _cross_share(self.cells)

    def save(self, path: Path) -> None:
        """Write a full snapshot with integer IDs encoded as decimal strings in an NPZ."""
        with path.open("wb") as stream:
            np.savez_compressed(stream, arcs=self.arcs, side_codes=self.side_codes,
                                node_ids=np.asarray(self.node_ids, dtype=str))


@dataclass(frozen=True)
class NullDraw:
    chain: int
    proposals: int
    cells: tuple[int, int, int, int]
    graph: DirectedGraph | None = None
    overlap: float | None = None
    move_proposed: tuple[int, int] | None = None
    move_accepted: tuple[int, int] | None = None
    warmup: bool = False

    @property
    def cross_share(self) -> float | None:
        return _cross_share(self.cells)


def _cells(tails, heads, sides):
    return tuple(np.bincount(2 * sides[tails] + sides[heads], minlength=4).tolist())


def _cross_share(cells):
    total = sum(cells)
    return (cells[1] + cells[2]) / total if total else None


def stub_crossing_share(out_share_a: float, in_share_a: float) -> float:
    """Expected crossing share of unrestricted stub matching, using A's two shares."""
    if not (0 <= out_share_a <= 1 and 0 <= in_share_a <= 1):
        raise ValueError("Side shares must be in [0, 1]")
    return out_share_a * (1 - in_share_a) + (1 - out_share_a) * in_share_a


@njit(cache=True)
def _arc_slots(tails, heads, nodes):
    slots = Dict.empty(types.int64, types.int64, n_keys=len(tails))
    for i in range(len(tails)):
        slots[tails[i] * nodes + heads[i]] = i
    return slots


@njit(inline="always")
def _swap_valid(tails, heads, slots, i, j, nodes):
    a, b = tails[i], heads[i]
    c, d = tails[j], heads[j]
    return (a != d and c != b and a * nodes + d not in slots and c * nodes + b not in slots)


@njit(inline="always")
def _triangle_third(tails, heads, slots, i, j, nodes):
    a, b, c = tails[i], heads[i], heads[j]
    closing = c * nodes + a
    if (a == c or closing not in slots
            or a * nodes + c in slots or b * nodes + a in slots or c * nodes + b in slots):
        return -1
    return slots[closing]


@njit(inline="always")
def _replace_head(tails, heads, slots, counts, sides, i, head):
    a, old_head = tails[i], heads[i]
    old_key = a * len(sides) + old_head
    new_key = a * len(sides) + head
    del slots[old_key]
    slots[new_key] = i
    heads[i] = head
    counts[2 * sides[a] + sides[old_head]] -= 1
    counts[2 * sides[a] + sides[head]] += 1


@njit(cache=True, nogil=True)
def _advance(tails, heads, starts, slots, sides, counts, proposed, accepted,
             rng, proposals, triangle_probability):
    m = len(heads)
    n = len(sides)
    for _ in range(proposals):
        triangle = rng.random() < triangle_probability
        proposed[int(triangle)] += 1
        i = rng.integers(0, m)
        b = heads[i]
        if triangle:
            lower, upper = starts[b], starts[b + 1]
            if lower == upper:
                continue
            j = rng.integers(lower, upper)
            k = _triangle_third(tails, heads, slots, i, j, n)
            if k < 0:
                continue
            c, a = heads[j], tails[i]
            _replace_head(tails, heads, slots, counts, sides, i, c)
            _replace_head(tails, heads, slots, counts, sides, j, a)
            _replace_head(tails, heads, slots, counts, sides, k, b)
        else:
            j = rng.integers(0, m)
            if not _swap_valid(tails, heads, slots, i, j, n):
                continue
            d = heads[j]
            _replace_head(tails, heads, slots, counts, sides, i, d)
            _replace_head(tails, heads, slots, counts, sides, j, b)
        accepted[int(triangle)] += 1


class _PairChain:
    def __init__(self, graph, rng, triangle_probability, track_overlap):
        n = len(graph.side_codes)
        if n and n * n - 1 > np.iinfo(np.int64).max:
            raise ValueError("Node positions cannot be packed into int64 arc keys")
        order = graph.arcs[:, 0].argsort(kind="stable")
        self.tails, self.heads = np.ascontiguousarray(graph.arcs[order].T)
        self.starts = np.r_[0, np.bincount(self.tails, minlength=n).cumsum()]
        self.slots = _arc_slots(self.tails, self.heads, n)
        if len(self.slots) != len(self.tails):
            raise ValueError("The pair null requires a simple graph with distinct arcs")
        self.start_keys = self.tails * n + self.heads if track_overlap else None
        self.sides = graph.side_codes
        self.counts = np.array(graph.cells, dtype=np.int64)
        self.proposed = np.zeros(2, dtype=np.int64)
        self.accepted = np.zeros(2, dtype=np.int64)
        self.triangle_probability = triangle_probability
        self.rng = rng

    def advance(self, proposals):
        if proposals:
            _advance(
                self.tails, self.heads, self.starts, self.slots, self.sides, self.counts,
                self.proposed, self.accepted, self.rng, proposals, self.triangle_probability,
            )

    def draw(self, graph, chain, save_graphs, warmup=False):
        m = len(self.tails)
        snapshot = None
        if save_graphs:
            snapshot = DirectedGraph(np.column_stack((self.tails, self.heads)), self.sides, graph.node_ids)
        overlap = None
        if self.start_keys is not None and m:
            keys = self.tails * len(self.sides) + self.heads
            overlap = np.intersect1d(self.start_keys, keys, assume_unique=True).size / m
        return NullDraw(
            chain, int(self.proposed.sum()), tuple(self.counts.tolist()), snapshot, overlap,
            tuple(self.proposed.tolist()), tuple(self.accepted.tolist()), warmup,
        )


def sample_pair_null(
    graph: DirectedGraph, settings: NullSettings | None = None, *,
    save_graphs: bool = False, track_overlap: bool = False, include_warmup: bool = False,
) -> Iterator[NullDraw]:
    """Sample simple digraphs at fixed proposal times in independent seeded chains.

    A switch selects two arc slots independently and uniformly, including equal
    slots. The new arcs occupy those same slots, and the inverse uses the same
    ordered choices with probability 1/m². A triangle proposal draws a uniform
    arc a→b, then a uniform outgoing arc b→c. Its inverse draws c→b, then b→a
    through the same pivot b, with the same probability 1/(m * outdegree(b)).
    This pairs all forward and reverse choices, including multiple pivots.
    Both move weights are constant. Invalid choices are self-transitions,
    including missing second arcs, missing triangles, loops and duplicates.
    Hence the graph-level transition kernel is symmetric and its stationary
    law is uniform. Switches plus triangle reversals connect the realizations.
    Equal switch slots give a self-transition and hence aperiodicity when
    the switch weight is positive. An empty graph has a single realization.

    Warmup and thinning are in units of the number of arcs. Optional graph
    snapshots own their edge arrays and include the fixed labels and isolates.
    """
    settings = settings or load_nulls()
    pair = settings.pair
    m = len(graph.arcs)
    for index in range(pair.chains):
        chain = _PairChain(graph, null_rng(settings.seed, NullStream.PAIR, index),
                           pair.triangle_probability, track_overlap)
        if include_warmup:
            yield chain.draw(graph, index, save_graphs, warmup=True)
            for _ in range(pair.warmup_sweeps):
                chain.advance(m)
                yield chain.draw(graph, index, save_graphs, warmup=True)
        else:
            chain.advance(m * pair.warmup_sweeps)
        for _ in range(pair.samples_per_chain):
            chain.advance(m * pair.thin_sweeps)
            yield chain.draw(graph, index, save_graphs)


@njit(cache=True)
def _advance_event(tails, heads, rng, steps, cycle_probability, proposed, accepted):
    m = len(tails)
    for _ in range(steps):
        i, j = rng.integers(0, m), rng.integers(0, m)
        if rng.random() < cycle_probability:
            proposed[1] += 1
            k = rng.integers(0, m)
            if (i != j and j != k and i != k and tails[i] != heads[j]
                    and tails[j] != heads[k] and tails[k] != heads[i]):
                heads[i], heads[j], heads[k] = heads[j], heads[k], heads[i]
                accepted[1] += 1
        else:
            proposed[0] += 1
            if i != j and tails[i] != heads[j] and tails[j] != heads[i]:
                heads[i], heads[j] = heads[j], heads[i]
                accepted[0] += 1


def _sample_event_switches(graph, settings, save_graphs):
    event = settings.event
    tails = graph.arcs[:, 0]
    m = len(tails)
    for index in range(event.chains):
        rng = null_rng(settings.seed, NullStream.EVENT_SWITCH, index)
        heads = graph.arcs[:, 1].copy()
        proposed = np.zeros(2, dtype=np.int64)
        accepted = np.zeros(2, dtype=np.int64)
        steps = m * event.switch_warmup_sweeps
        for _ in range(event.samples_per_chain):
            steps += m * event.switch_thin_sweeps
            _advance_event(tails, heads, rng, steps, event.cycle_probability, proposed, accepted)
            steps = 0
            cells = _cells(tails, heads, graph.side_codes)
            snapshot = None
            if save_graphs:
                snapshot = DirectedGraph(np.column_stack((tails, heads)), graph.side_codes, graph.node_ids)
            yield NullDraw(index, int(proposed.sum()), cells, snapshot,
                           move_proposed=tuple(proposed.tolist()), move_accepted=tuple(accepted.tolist()))


def sample_event_null(
    graph: DirectedGraph, settings: NullSettings | None = None, *, save_graphs: bool = False,
    method: str = "rejection",
) -> Iterator[NullDraw]:
    """Draw uniformly from loop-free matchings of distinguishable event stubs.

    Rejection sampling permutes incoming stub positions, giving every labeled bijection equal
    probability. Rejecting the whole permutation on any loop conditions that
    law on loop freedom. Accepted permutations are independent. Repeated arcs
    are allowed. The induced multigraph law weights each graph by the number
    of stub matchings producing it: for fixed strengths its weight is
    proportional to 1 / product(m_ij!), where m_ij is its arc multiplicity.
    A rejection draw that exhausts its attempt limit raises an error.

    The switch method targets the same law at stationarity. It swaps two
    uniformly sampled stub slots or rotates three, keeping invalid proposals
    as self-transitions. Reversing the slot order gives the inverse with the
    same probability. Equal slots give positive self-transitions.

    Three events with one incoming and one outgoing stub at each of three
    nodes give the smallest swap-only obstruction. The two legal matchings
    are the opposite directed triangles. Any swap creates a loop, while one
    rotation reverses the triangle. With at most two events, any two distinct
    matchings differ by a single swap.

    The symmetric difference of two matchings splits into alternating cycles
    in the bipartite stub graph. On a chordless cycle of length at least eight,
    consecutive tails along the cycle meet just three heads between them.
    A fourth head must be forbidden to both, so both tails have that head's
    node label. Their allowed neighbors are then identical, giving a chord.
    To split an alternating cycle at an allowed chord, first flip the path
    whose end edges are matched, together with the chord. The other path
    and chord then form an alternating cycle and can be flipped to finish
    the original flip. Induction leaves only four-edge swaps and six-edge
    rotations. Both have positive proposal probability, so every pair of
    legal matchings communicates. Report convergence diagnostics for the
    retained switch draws.
    """
    settings = settings or load_nulls()
    if method == "switch":
        yield from _sample_event_switches(graph, settings, save_graphs)
        return
    if method != "rejection":
        raise ValueError(f"Unknown event null sampling method: {method!r}")
    event = settings.event
    tails = graph.arcs[:, 0]
    incoming = graph.arcs[:, 1].copy()
    for index in range(event.chains):
        rng = null_rng(settings.seed, NullStream.EVENT, index)
        proposals = 0
        for _ in range(event.samples_per_chain):
            for _ in range(event.max_attempts_per_sample):
                proposals += 1
                heads = rng.permutation(incoming)
                if not np.any(tails == heads):
                    break
            else:
                raise RuntimeError(
                    f"Event chain {index} found no loop-free match in "
                    f"{event.max_attempts_per_sample} attempts for one draw"
                )
            snapshot = None
            if save_graphs:
                snapshot = DirectedGraph(np.column_stack((tails, heads)), graph.side_codes, graph.node_ids)
            yield NullDraw(index, proposals, _cells(tails, heads, graph.side_codes), snapshot)
