"""Count observed events and distinct directed pairs within one layer."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class MixingCounts:
    events: int
    pairs: int
    cross_events: int
    cross_pairs: int

    @property
    def event_cross_share(self) -> float | None:
        return self.cross_events / self.events if self.events else None

    @property
    def pair_cross_share(self) -> float | None:
        return self.cross_pairs / self.pairs if self.pairs else None


def count_mixing(
    interactions: Iterable[tuple[int | None, int | None]], side: Mapping[int, str],
) -> MixingCounts:
    """Count edges between distinct users in the supplied side mapping."""
    pairs = set()
    events = cross_events = cross_pairs = 0
    for actor, target in interactions:
        if actor is None or target is None or actor == target or actor not in side or target not in side:
            continue
        crossing = side[actor] != side[target]
        events += 1
        cross_events += crossing
        if (actor, target) not in pairs:
            pairs.add((actor, target))
            cross_pairs += crossing
    return MixingCounts(events, len(pairs), cross_events, cross_pairs)
