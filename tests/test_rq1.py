import numpy as np
import pytest

from wtad.rq1 import (
    Interaction, LAYERS, cohort_report, cohort_variants, directed_mixing,
    distinct_pairs, induce, prepare_inputs, same_post_ladders,
)
from wtad.rq1_synthetic import require_real_inputs, synthetic_inputs


def test_synthetic_fixture_columns():
    interactions, stance = synthetic_inputs(np.random.default_rng(11))
    assert set(interactions[0]) == {
        "actor", "target_author", "layer", "target_post_id", "time", "time_kind", "flags",
        "source_post_id", "late_target",
    }
    assert set(stance[0]) == {"user", "side", "confidence", "evidence_post_ids"}
    assert {row["side"] for row in stance} == {"A", "B", "mixed", "neutral", "insufficient"}
    assert all(row["time_kind"] == ("source_post" if row["layer"] == "repost" else "action")
               for row in interactions)


def test_mixing_counts_and_plan_denominator_example():
    labels = {1: "A", 2: "A", 3: "B", 4: "B"}
    arcs = [(1, 3)] * 4 + [(1, 2), (3, 4)]
    events = directed_mixing(arcs, labels)
    pairs = directed_mixing(set(arcs), labels)
    assert events["counts"] == {"A": {"A": 1, "B": 4}, "B": {"A": 0, "B": 1}}
    assert events["row_percentages"] == {"A": {"A": 20, "B": 80}, "B": {"A": 0, "B": 100}}
    assert (events["cross_share"], pairs["cross_share"]) == (4 / 6, 1 / 3)
    assert events["directional_shares"]["AB"] == {
        "numerator": 4, "sender_side_denominator": 5, "share_of_sender_side": 4 / 5, "share_of_all": 4 / 6,
    }
    assert events["directional_shares"]["BA"]["share_of_sender_side"] == 0
    reverse = directed_mixing([(3, 1), (3, 4)], labels)
    assert reverse["directional_shares"]["BA"]["share_of_sender_side"] == 0.5


def test_mixing_undefined_and_single_side():
    assert directed_mixing([], {})["cross_share"] is None
    assert directed_mixing([], {})["directional_shares"]["AB"]["share_of_all"] is None
    same_side = directed_mixing([(1, 2)], {1: "A", 2: "A"})
    assert same_side["cross_share"] == 0
    assert same_side["row_percentages"]["B"] == {"A": None, "B": None}
    assert same_side["directional_shares"]["BA"]["share_of_sender_side"] is None
    assert same_side["directional_shares"]["BA"]["share_of_all"] == 0


def test_label_attrition_counts_endpoints_and_distinct_accounts():
    labels = dict(enumerate(("A", "B", "mixed", "neutral", "insufficient")))
    arcs = [(0, 1), (0, 0), (2, 0), (2, 3), (1, 3), (4, 5), (5, 4)]
    rows = [dict(actor=a, target_author=b, layer="reply", target_post_id=10 + i)
            for i, (a, b) in enumerate(arcs)]
    stance = [dict(user=user, side=side) for user, side in labels.items()]
    eligible, binary, attrition = prepare_inputs(rows, stance)
    assert binary == {0: "A", 1: "B"}
    assert distinct_pairs(eligible["reply"]) == {(0, 1)}
    assert attrition["reply"] == {
        "input_events": 7, "eligible_events": 1, "events_dropped_for_labels": 5, "labelled_self_events_dropped": 1,
        "excluded_labels": {
            "mixed": {"actor_endpoints": 2, "target_endpoints": 0, "distinct_accounts": 1},
            "neutral": {"actor_endpoints": 0, "target_endpoints": 2, "distinct_accounts": 1},
            "insufficient": {"actor_endpoints": 1, "target_endpoints": 1, "distinct_accounts": 1},
            "missing": {"actor_endpoints": 1, "target_endpoints": 1, "distinct_accounts": 1},
        },
    }
    with pytest.raises(ValueError, match="Duplicate stance"):
        prepare_inputs([], stance + stance)
    with pytest.raises(ValueError, match="Unknown stance"):
        prepare_inputs([], [dict(user=1, side="unknown")])


def test_common_is_intersected_once_even_if_a_layer_becomes_empty():
    labels = {1: "A", 2: "B", 3: "B", 4: "A"}
    edges = {
        "reply": [Interaction(1, 3, "reply", 30), Interaction(4, 2, "reply", 20)],
        "repost": [Interaction(1, 2, "repost", 20)],
        "quote": [Interaction(2, 1, "quote", 10)],
    }
    variants = cohort_variants(edges)
    assert all(members == {1, 2} for members in variants["common"].values())
    assert all(members == {1, 2, 3, 4} for members in variants["union"].values())
    assert variants["layer_specific"]["repost"] == {1, 2}
    reports = {name: cohort_report(edges, induce(edges, cohort), cohort, variants, labels)
               for name, cohort in variants.items()}
    reply = reports["common"]["reply"]
    assert reply["pairs"]["cross_share"] is None
    assert reply["accounts_outside_cohort"] == [3, 4]
    assert reply["original_layer_accounts_inactive_after_induction"] == [1, 2]
    assert reply["events_removed"] == reply["pairs_removed"] == 2
    assert (reply["active_senders"], reply["active_recipients"], reply["active_in_both_roles"]) == (0, 0, 0)
    assert reports["common"]["repost"]["pairs"]["cross_share"] == 1
    assert reports["common"]["quote"]["cross_direction_activity"]["BA"] == {
        "active_senders": 1, "active_recipients": 1,
    }
    assert reports["union"]["reply"]["active_senders"] == 2
    assert reports["layer_specific"]["repost"]["union_accounts_outside_cohort"] == [3, 4]
    assert all(not members for members in cohort_variants(edges | {"quote": []})["common"].values())


def test_same_post_plan_worked_table():
    labels = {1: "A", 2: "A"}
    edges = dict((layer, []) for layer in LAYERS)
    user = 3
    samples = [(1, "reply", 16, 20), (1, "repost", 4, 5),
               (2, "reply", 1, 5), (2, "repost", 4, 20)]
    for post, layer, crossing, total in samples:
        for i in range(total):
            labels[user] = "B" if i < crossing else "A"
            edges[layer].append(Interaction(user, post, layer, post))
            user += 1
    ladders, differences = same_post_ladders(edges, labels)
    result = ladders["pairwise"]["reply_minus_repost"]
    assert result["matched_posts"] == 2
    for step in ("actor_author_pairs", "actor_once_per_post", "actor_once_per_shared_post"):
        values = result["estimates"][step]
        assert values["layers"]["reply"] == {"crossing": 17, "total": 25, "share": 0.68}
        assert values["layers"]["repost"] == {"crossing": 8, "total": 25, "share": 0.32}
        assert values["difference"] == pytest.approx(0.36)
    assert result["estimates"]["equal_weight_within_post"]["difference"] == 0
    assert differences["pairwise"]["reply_minus_repost"] == [(1, 0), (2, 0)]
    assert ladders["all_three"]["reply_minus_repost"]["estimates"]["equal_weight_within_post"]["difference"] is None


def test_ladder_distinguishes_counting_units_and_keeps_zero_crossing_matched_posts():
    labels = {1: "A", 2: "A", 3: "B", 4: "B"}
    edges = {
        "reply": [Interaction(a, 1, "reply", post) for a, post in [(2, 10), (2, 10), (2, 11), (3, 12)]],
        "repost": [Interaction(2, 1, "repost", 10), Interaction(4, 1, "repost", 11)],
        "quote": [Interaction(3, 1, "quote", 10)],
    }
    ladders, _ = same_post_ladders(edges, labels)
    pairwise = ladders["pairwise"]
    row = pairwise["reply_minus_repost"]
    a, b, c, d = row["estimates"].values()
    assert row["eligible_posts"] == {"reply": 3, "repost": 2}
    assert row["matched_posts"] == 2
    assert a["layers"]["reply"]["share"] == 0.5
    assert b["layers"]["reply"]["share"] == 1 / 3
    assert c["layers"]["reply"]["share"] == 0
    assert d["difference"] == -0.5
    assert pairwise["quote_minus_repost"]["matched_posts"] == 1
    assert pairwise["reply_minus_quote"]["matched_posts"] == 1
    assert ladders["all_three"]["reply_minus_repost"]["estimates"]["equal_weight_within_post"]["difference"] == 0
    invalid = edges | {"quote": [Interaction(3, 2, "quote", 10)]}
    with pytest.raises(ValueError, match="Conflicting authors"):
        same_post_ladders(invalid, labels)


def test_real_stub_requires_affirmative_frozen_marker_and_stance(tmp_path):
    plan = tmp_path / "analysis_plan.md"
    plan.write_text("NOT FROZEN — freeze = Harry adds `FROZEN <date>` line and tags `plan-v1`\n"
                    "Example: `FROZEN 2026-12-06`\nFROZEN 2026-02-30\n", encoding="utf-8")
    stance = tmp_path / "stance_synthetic_method.parquet"
    with pytest.raises(RuntimeError, match="FROZEN marker in analysis_plan.md and stance labels"):
        require_real_inputs(stance.name, tmp_path)
    with plan.open("a", encoding="utf-8") as stream:
        stream.write("FROZEN 2026-12-06\n")
    with pytest.raises(RuntimeError, match="existing stance_"):
        require_real_inputs(stance.name, tmp_path)
    stance.touch()
    with pytest.raises(RuntimeError, match="execution is a stub"):
        require_real_inputs(stance.name, tmp_path)
