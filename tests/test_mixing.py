from tests.fixture.generate import A1, A2, B1, B2, WORKED_REPOSTS
from wtad.mixing import MixingCounts, count_mixing
from wtad.records import classify


def test_worked_repost_denominators_are_six_events_and_three_ordered_pairs(rows):
    side = {A1: "A", A2: "A", B1: "B", B2: "B"}
    actions = [action for name in WORKED_REPOSTS for action in classify(rows[name])]
    assert all(action.layer == "repost" for action in actions)
    assert [(action.actor, action.target_author) for action in actions] == [(A1, B1)] * 4 + [(A1, A2), (B1, B2)]
    assert len({action.target_post_id for action in actions if action.target_author == B1}) == 4
    result = count_mixing(((action.actor, action.target_author) for action in actions), side)
    assert (result.events, result.pairs) == (6, 3)
    assert (result.cross_events, result.events, result.cross_pairs, result.pairs) == (4, 6, 1, 3)
    assert result.event_cross_share == 4 / 6
    assert result.pair_cross_share == 1 / 3


def test_count_mixing_treats_opposite_directions_as_distinct_pairs():
    assert count_mixing([(0, 1), (1, 0), (0, 1)], {0: "A", 1: "B"}) == MixingCounts(3, 2, 3, 2)


def test_empty_denominator_is_undefined_after_excluding_ineligible_endpoints():
    counts = count_mixing([(0, 0), (0, 2), (None, 0), (0, None)], {0: "A"})
    assert counts == MixingCounts(0, 0, 0, 0)
    assert counts.event_cross_share is counts.pair_cross_share is None
