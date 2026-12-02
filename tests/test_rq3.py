import json
from dataclasses import replace

import networkx as nx
import numpy as np
import pytest

from wtad import rq3
from wtad.cli import main
from wtad.rq1 import Interaction, LAYERS
from wtad.rq3_synthetic import (CONCENTRATION_FIGURE, REMOVAL_FIGURE, RESULT, SEED, approximation_check,
                                draw_figures, simulate_null, synthetic_inputs)


def test_unordered_fold_partition_keeps_directions_layers_and_repeats_together():
    events = [Interaction(a, b, layer, post) for a in range(8) for b in range(8) if a != b
              for layer in LAYERS for post in (1, 2)]
    folds = rq3.split_folds(events, 42)
    pairs = [{tuple(sorted((e.actor, e.target))) for e in fold.events} for fold in folds]
    assert set.union(*pairs) == {(a, b) for a in range(8) for b in range(a + 1, 8)}
    assert pairs[0] and pairs[1] and pairs[0].isdisjoint(pairs[1])
    for fold in folds:
        assert len(fold.events) == len(pairs[fold.number - 1]) * 12
        assert all(rq3.pair_fold(e.actor, e.target, 42) == fold.number for e in fold.events)
    reordered = rq3.split_folds(reversed(events), 42)
    assert [set(fold.events) for fold in reordered] == [set(fold.events) for fold in folds]
    assert [set(fold.events) for fold in rq3.split_folds(events, 43)] != [set(fold.events) for fold in folds]


def test_training_ranks_distinct_partners_and_respects_configured_layers():
    seed = 42
    partners = [node for node in range(1, 20) if rq3.pair_fold(0, node, seed) == 1][:3]
    first, second, third = partners
    labels = {0: "A", first: "B", second: "B", third: "B", 20: "A"}
    triplets = [(0, first, "reply"), (0, first, "reply"), (first, 0, "repost"),
                (0, second, "quote"), (20, third, "reply")]
    rows = [dict(actor=a, target_author=b, layer=layer, target_post_id=post)
            for post, (a, b, layer) in enumerate(triplets)]
    stance = [dict(user=user, side=side) for user, side in labels.items()]
    folds, cohort = rq3.prepare_folds(rows, stance, seed=seed, layers=("reply", "repost"),
                                      cohort={0, first, second, third})
    training = rq3.rank_training(folds[0], cohort)
    order = [training.accounts[i] for i in training.bridge_order]
    assert set(order[:2]) == {0, first}
    assert set(order[2:]) == {second, third}
    empty = rq3.rank_training(replace(folds[0], events=()), cohort)
    assert order[:2] == [node for node in empty.accounts if node in {0, first}]
    assert order[2:] == [node for node in empty.accounts if node in {second, third}]
    assert training.cross_partners.tolist() == [int(node in {0, first}) for node in training.accounts]
    assert training.total_degree.tolist() == [2 if node in {0, first} else 0 for node in training.accounts]
    with pytest.raises(ValueError, match="binary stance label"):
        rq3.prepare_folds(rows, stance, seed=seed, cohort={99})


def test_fold_two_shuffle_and_changes_cannot_change_training_ranking(monkeypatch):
    rows, stance, _ = synthetic_inputs(64, np.random.default_rng(11), planted=True)
    (training, held_out), labels = rq3.prepare_folds(rows, stance, seed=12)
    shuffled = np.random.default_rng(13).permutation(len(held_out.events))
    shuffled_events = tuple(held_out.events[i] for i in shuffled)
    held_out_permuted = replace(held_out, events=shuffled_events)
    held_out_changed = replace(held_out, events=shuffled_events[:len(shuffled_events) // 3])
    fit = rq3.rank_training
    captured = []

    def record(fold, cohort):
        assert fold is training
        result = fit(fold, cohort)
        captured.append(result.bridge_order.tolist())
        return result

    monkeypatch.setattr(rq3, "rank_training", record)
    first, second, third = [rq3.evaluate_order(training, test, labels, random_draws=10, bootstrap_draws=0)
                            for test in (held_out, held_out_permuted, held_out_changed)]
    assert captured[0] == captured[1] == captured[2]
    assert first == second
    assert third["original_crossing_links"] < first["original_crossing_links"]
    with pytest.raises(AssertionError, match="Foreign dyad"):
        fit(replace(training, events=training.events + held_out.events[:1]), labels)


def test_coarsening_keeps_side_quotas_and_removal_keeps_original_denominator():
    training = rq3.Training(tuple(range(5)), ("A", "A", "A", "B", "B"), [],
                            np.array([4, 2, 3, 0, 0]), np.array([0, 0, 0, 1, 1]), np.zeros(5), np.arange(5))
    cells, counts = rq3.matching_cells(training, np.array([0, 3]))
    assert counts == {"initial_sparse_target_cells": 1, "coarsened_target_cells": 1,
                      "final_target_cells": 2, "coarsening_level_by_side": {"A": 1, "B": 0}}
    assert [(set(pool), quota) for pool, quota in cells] == [({0, 1, 2}, 1), ({3, 4}, 1)]
    crossing = [(0, 3, "reply"), (0, 3, "quote"), (4, 2, "reply")]
    result = rq3.removal_curve(training, crossing, 100, np.random.default_rng(1))
    for row in result:
        assert row["removed_count"] == 1
        assert row["targeted_retained_share"] == pytest.approx(1 / 3)
        assert row["high_degree_retained_share"] == pytest.approx(1 / 3)
        assert row["matched_random"]["interval95"] == pytest.approx([1 / 3, 1])
        assert row["matched_random"]["defined_draws"] == 100
    empty = rq3.removal_curve(training, [], 10, np.random.default_rng(1))[0]
    assert empty["targeted_retained_share"] is empty["matched_random"]["interval95"] is None


def test_concentration_pair_and_account_overlap():
    labels = {0: "A", 1: "A", 2: "B", 3: "B", 4: "A"}
    events = [Interaction(a, b, layer, 0) for a, b, layer in
              [(0, 2, "reply"), (0, 2, "reply"), (0, 3, "reply"), (1, 2, "reply"), (0, 2, "quote")]]
    result = rq3.concentration_report(rq3.split_folds(events, 0), labels, ("reply", "quote"), 0)
    reply = result["scopes"]["reply"]
    assert reply["crossing_pairs"] == 3
    assert reply["senders"]["gini"] == pytest.approx(1 / 6)
    assert reply["recipients"]["top_share"][1] == pytest.approx(2 / 3)
    assert result["scopes"]["pooled"]["crossing_pairs"] == 4
    assert result["scopes"]["pairs_in_multiple_layers"]["crossing_pairs"] == 1
    assert result["top_accounts_in_every_layer"]["senders"]["pooled_pair_share"][1] == 3 / 4


def test_predictor_statistics_and_approximation():
    scores = np.array([[0, 2, 1], [1, 1, 1], [2, 0, 1]])
    rho, precision = rq3.rank_statistics(scores, np.arange(3), 1)
    assert rho == pytest.approx([1, -1, float("nan")], nan_ok=True)
    assert precision.tolist() == [1, 0, 0]
    exact, k = rq3.betweenness(nx.path_graph(5), 1)
    assert k == 5
    assert exact == pytest.approx([0, 1 / 2, 2 / 3, 1 / 2, 0])
    diagnostic = approximation_check()
    assert diagnostic["sampled_sources"] == rq3.BETWEENNESS_SOURCES
    assert diagnostic["mean_absolute_error"] < 0.003
    assert diagnostic["spearman"] > 0.90


def test_small_planted_and_null_validation():
    rows, stance, bridges = synthetic_inputs(240, np.random.default_rng(SEED), planted=True)
    result = rq3.analyze(rows, stance, seed=SEED, random_draws=100, bootstrap_draws=24)
    assert len(bridges) == 12
    assert result["interpretation"] == "Bridge is a structural description only."
    for order in result["fold_orders"]:
        assert order["evaluation_fold"] != order["training_fold"]
        point = order["removal_curve"][2]
        assert point["matched_random"]["interval95"][0] - point["targeted_retained_share"] > 0.08
        assert set(order["who_bridges"]["predictors"]) == {"total_degree", "k_shell", "betweenness"}
        assert order["who_bridges"]["predictors"]["betweenness"]["spearman"]["defined_draws"] == 24
    null = simulate_null(8, size=100, random_draws=64)
    assert all(row["defined"] == 8 for row in null["comparisons"])
    assert 0.80 <= null["pooled_coverage"] <= 1
    assert null == simulate_null(8, size=100, random_draws=64)
    assert null["mean_fold_pearson_correlations"]["potential_crossing_partners"]["mean"] == pytest.approx(-1)
    false_positives = sum(row["below"] for row in null["comparisons"])
    assert null["claim_direction_false_positive_rate"] == {
        "numerator": false_positives, "denominator": 64, "rate": false_positives / 64,
    }
    for row in null["comparisons"]:
        groups = row["by_coarsening"].values()
        assert all(sum(group[key] for group in groups) == row[key] for key in ("inside", "below", "above"))


@pytest.mark.slow
def test_figures_read_only_saved_json(tmp_path):
    rows, stance, _ = synthetic_inputs(80, np.random.default_rng(SEED), planted=True)
    result = rq3.analyze(rows, stance, seed=SEED, random_draws=20, bootstrap_draws=0)
    (tmp_path / "results").mkdir()
    (tmp_path / RESULT).write_text(json.dumps({"planted": result}, allow_nan=False), encoding="utf-8")
    draw_figures(tmp_path)
    for name in (REMOVAL_FIGURE, CONCENTRATION_FIGURE):
        assert (tmp_path / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_real_cli_refuses_unfrozen_plan(capsys, monkeypatch, tmp_path):
    run_real = rq3.run_real
    monkeypatch.setattr(rq3, "run_real", lambda topic, stance, **kwargs: run_real(
        topic, stance, project=tmp_path, **kwargs))
    monkeypatch.setenv("WTAD_DATA_ROOT", str(tmp_path))
    (tmp_path / "analysis_plan.md").write_text("**NOT FROZEN.**\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="1"):
        main(["rq3", "--real"])
    assert "Missing input: an affirmative FROZEN marker in analysis_plan.md." in capsys.readouterr().err
    (tmp_path / "analysis_plan.md").write_text("**FROZEN.**\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="1"):
        main(["rq3", "--real"])
    assert "Record the dated blinded G2 topic decision" in capsys.readouterr().err
