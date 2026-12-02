import json

import numpy as np
import pytest

from wtad.cli import main
from wtad.inference import (
    PooledFit, cluster_bootstraps, cluster_share_draws, dyadic_covariance, dyadic_meat, fit_pooled, holm_adjust,
    label_error_sensitivity, pooled_contrasts, same_post_inference, sesoi_verdict,
)
from wtad.rq1 import Interaction, LAYERS
from wtad.rq1_coverage import simulate_coverage
from wtad.rq1_synthetic import COVERAGE_RESULT, RESULT, estimate_synthetic


def test_dyadic_meat_and_covariance_agree_with_double_sum():
    rng = np.random.default_rng(1515)
    maximum = 0.0
    for n in range(5, 45):
        actor = rng.integers(0, 11, n)
        target = (actor + rng.integers(1, 11, n)) % 11
        endpoints = np.column_stack((actor, target))
        # Ensure exact repeats, reversed arcs and a shared endpoint across roles.
        endpoints[:4] = [(0, 1), (1, 0), (0, 1), (2, 0)]
        design = np.column_stack((np.ones(n), rng.normal(size=(n, 2))))
        outcome = rng.normal(size=n)
        coefficients = np.linalg.lstsq(design, outcome, rcond=None)[0]
        scores = design * (outcome - design @ coefficients)[:, None]
        bread = np.linalg.inv(design.T @ design)
        expected = np.zeros((3, 3))
        node_sets = [set(pair) for pair in endpoints]
        for i, left in enumerate(node_sets):
            for j, right in enumerate(node_sets):
                if left & right:
                    expected += np.outer(scores[i], scores[j])
        size = len(set.union(*node_sets))
        reference = bread @ expected @ bread.T
        actual = dyadic_covariance(endpoints, scores, bread)
        maximum = max(maximum, np.max(np.abs(dyadic_meat(endpoints, scores) - expected)),
                      np.max(np.abs(actual - reference * size / (size - 1))))
        np.testing.assert_allclose(dyadic_covariance(endpoints, scores, bread, finite_sample=False),
                                   reference, atol=1e-10, rtol=0)
    print(f"Maximum absolute discrepancy across 40 synthetic double sums: {maximum:.3e}")
    assert maximum <= 1e-10
    with pytest.raises(ValueError, match="distinct endpoints"):
        dyadic_meat([[0, 0]], [[1.0]])


def test_one_pooled_model_exactly_reproduces_raw_differences():
    endpoints = [(0, 1), (0, 2), (0, 3), (1, 0), (2, 0),
                 (3, 0), (1, 3), (3, 2), (2, 1), (2, 3)]
    layers = [0, 0, 0, 1, 1, 1, 1, 2, 2, 2]
    crossing = [1, 0, 0, 1, 0, 0, 1, 0, 1, 1]
    fit = fit_pooled(endpoints, layers, crossing)
    assert fit.contrast(1, 0) == 2 / 4 - 1 / 3
    assert fit.contrast(2, 0) == 2 / 3 - 1 / 3
    assert fit.contrast(1, 2) == 2 / 4 - 2 / 3
    design = np.asarray(layers)[:, None] == np.arange(3)
    np.testing.assert_allclose(fit.shares, np.linalg.lstsq(design, crossing, rcond=None)[0])


def test_empty_and_degenerate_inference():
    for endpoints, layers, crossing in (([], [], []), ([(1, 2), (1, 2)], [0, 1], [0, 0])):
        fit = fit_pooled(endpoints, layers, crossing)
        result = pooled_contrasts(fit, 5, measurement_adequate=True)
        assert result["reply_minus_repost"]["effect_pp"] == (0 if endpoints else None)
        for row in result.values():
            assert row["ci95_pp"] is row["p"] is row["holm_p"] is None
            assert row["sesoi_verdict"] == "unresolved_measurement_problem"
    assert pooled_contrasts(fit, 5, measurement_adequate=True)["reply_minus_quote"]["effect_pp"] is None
    with pytest.raises(ValueError, match="one layer and crossing outcome"):
        fit_pooled([[0, 1, 2], [1, 2, 3]], [0, 1, 2], [0, 0, 0])


def test_holm_adjusts_all_three_and_is_monotone():
    assert holm_adjust({"a": 0.03, "b": 0.01, "c": 0.04}) == {"a": 0.06, "b": 0.03, "c": 0.06}
    assert holm_adjust({"a": 0.02, "b": None, "c": 0.8}) == {"a": 0.06, "b": None, "c": 1.0}
    assert holm_adjust({"a": 0.04, "b": 0.04, "c": 1}) == {"a": 0.12, "b": 0.12, "c": 1}


@pytest.mark.parametrize(("interval", "adequate", "expected"), [
    ([-4.9, 4.9], True, "precise_gap_under_sesoi"),
    ([-4.9, 5], True, "interval_includes_meaningful_effects"),
    ([-9, 2], True, "interval_includes_meaningful_effects"),
    ([6, 9], True, "interval_includes_meaningful_effects"),
    ([-1, 1], False, "unresolved_measurement_problem"),
    (None, True, "unresolved_measurement_problem"),
])
def test_equivalence_outcomes(interval, adequate, expected):
    assert sesoi_verdict(interval, 5, measurement_adequate=adequate) == expected


def test_equivalence_reports_narrower_90_percent_classification():
    covariance = np.diag([0.0004, 0.0004, 0.0004])
    fit = PooledFit(np.array([0.3, 0.3, 0.3]), np.full(3, 500), covariance, covariance, 1_000)
    row = pooled_contrasts(fit, 5, measurement_adequate=True)["reply_minus_repost"]
    assert row["ci95_pp"][0] < -5 < row["ci90_pp"][0] < row["ci90_pp"][1] < 5 < row["ci95_pp"][1]
    assert row["sesoi_verdict"] == "interval_includes_meaningful_effects"
    assert row["sesoi_verdict_90"] == "precise_gap_under_sesoi"
    inadequate = pooled_contrasts(fit, 5, measurement_adequate=False)["reply_minus_repost"]
    assert inadequate["sesoi_verdict_90"] == "unresolved_measurement_problem"


def test_role_bootstraps_resample_clusters_together_across_layers():
    endpoints = np.array([(0, 2), (1, 2), (0, 2), (1, 2)])
    layers = np.array([0, 0, 1, 1])
    crossing = np.array([0, 1, 0, 1])
    rng = np.random.default_rng(1)
    draws = cluster_share_draws(endpoints[:, 0], layers, crossing, 100, rng)
    assert np.unique(draws[:, 0]).size == 3
    np.testing.assert_array_equal(draws[:, 0], draws[:, 1])
    result = cluster_bootstraps(endpoints, layers, crossing, 100, rng)
    assert result["actor"]["contrasts_pp"]["reply_minus_repost"]["interval95"] == [0, 0]
    assert result["target"]["clusters"] == 1
    assert result["target"]["contrasts_pp"]["reply_minus_repost"]["interval95"] is None
    assert result["actor"]["contrasts_pp"]["reply_minus_quote"]["defined_draws"] == 0


def test_target_author_bootstrap_and_leave_one_out_weight_posts():
    rng = np.random.default_rng(1)
    result = same_post_inference([(1, 1.0), (1, 0.5), (2, -1.0)], 999, rng)
    bootstrap = result["author_bootstrap_pp"]
    assert bootstrap["interval95"] == [-100, 75]
    assert bootstrap["median"] == pytest.approx(100 / 6)
    first, second = result["leave_one_target_author_out"]
    assert (first["posts_removed"], first["posts_remaining"], first["effect_without_author_pp"]) == (2, 1, -100)
    assert second["effect_without_author_pp"] == 75
    assert second["change_from_full_pp"] == pytest.approx(75 - 100 / 6)
    assert same_post_inference([], 10, rng)["leave_one_target_author_out"] == []
    only = same_post_inference([(1, 0.5)], 10, rng)
    assert only["leave_one_target_author_out"][0]["effect_without_author_pp"] is None
    assert only["author_bootstrap_pp"]["interval95"] is None


def test_label_error_recovers_known_asymmetric_misclassification():
    edges = {layer: [] for layer in LAYERS}
    labels, truth = {}, {}
    for i in range(160):
        actor, assigned_a, assigned_b = 3 * i, 3 * i + 1, 3 * i + 2
        labels.update({actor: "A", assigned_a: "A", assigned_b: "B"})
        truth[actor] = "B" if i % 16 < 4 else "A"
        truth[assigned_a] = "B" if i % 4 == 0 else "A"
        truth[assigned_b] = "B"
        edges["repost"].append(Interaction(actor, assigned_a, "repost", 2 * i))
        edges["reply"].append(Interaction(actor, assigned_b, "reply", 2 * i + 1))
        edges["quote"].append(Interaction(actor, assigned_b, "quote", 2 * i + 1))
    fit = {layer: np.mean([truth[e.actor] != truth[e.target] for e in arcs])
           for layer, arcs in edges.items()}
    assert fit == {"reply": 0.75, "repost": 0.375, "quote": 0.75}
    result = label_error_sensitivity(edges, labels, {"A": (250, 750), "B": (0, 1000)},
                                     599, np.random.default_rng(700))
    assert result["held_out_posteriors_by_assigned_side"]["A"] == {
        "alpha": 251, "beta": 751, "wrong": 250, "correct": 750,
    }
    for unit in ("pairs", "events"):
        for layer, value in fit.items():
            lo, hi = result["cross_shares"][unit][layer]["interval95"]
            assert lo <= value <= hi
        lo, hi = result["contrasts_pp"][unit]["reply_minus_repost"]["interval95"]
        assert lo < 37.5 < hi < 100
        assert result["contrasts_pp"][unit]["reply_minus_quote"]["interval95"] == [0, 0]
    same_post = result["same_post_contrasts_pp"]["pairwise"]
    assert same_post["reply_minus_quote"]["interval95"] == [0, 0]
    assert same_post["reply_minus_repost"]["interval95"] is None


def test_small_coverage_simulation_is_reproducible():
    options = dict(nodes=32, pairs_per_layer=150, replications=12, bootstrap_draws=15, seed=8)
    result = simulate_coverage(**options)
    assert result == simulate_coverage(**options)
    assert result["true_reply_minus_repost_pp"] == pytest.approx(16)
    for row in result["methods"].values():
        assert row["defined_intervals"] + row["undefined_intervals"] == 12
        assert row["coverage"] == row["covered"] / row["defined_intervals"]
        assert row["mean_interval_width_pp"] > 0
    tiny = simulate_coverage(nodes=4, pairs_per_layer=5, replications=2, bootstrap_draws=2)
    assert tiny["node_effect"]["actor_amplitude"] + tiny["node_effect"]["target_amplitude"] <= 1 - 0.864


@pytest.mark.slow
def test_cli_publishes_strict_json_and_replots_from_saved_result(tmp_path, monkeypatch):
    from wtad import rq1_synthetic

    config = tmp_path / "config"
    config.mkdir()
    (config / "project.toml").write_text("[inference]\nsesoi_percentage_points=5\n", encoding="utf-8")
    synthetic_run = rq1_synthetic.run_synthetic
    draw = rq1_synthetic.draw_figures
    monkeypatch.setattr(rq1_synthetic, "run_synthetic", lambda: synthetic_run(tmp_path))
    monkeypatch.setattr(rq1_synthetic, "estimate_synthetic",
                        lambda value: estimate_synthetic(value, bootstrap_draws=21, label_draws=25))
    monkeypatch.setattr(rq1_synthetic, "simulate_coverage", lambda: simulate_coverage(
        nodes=32, pairs_per_layer=150, replications=5, bootstrap_draws=15
    ))
    monkeypatch.setattr(rq1_synthetic, "draw_figures", lambda project=tmp_path: None)
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "mpl-cache"))
    assert main(["rq1", "--synthetic"]) == 0
    rq1 = json.loads((tmp_path / RESULT).read_text(encoding="utf-8"))
    assert rq1["coverage"] == json.loads((tmp_path / COVERAGE_RESULT).read_text(encoding="utf-8"))
    assert rq1["pooled_pair_lpm"]["contrasts_match_raw_exactly"] is True
    assert rq1["same_post"]["common"]["all_three"]["reply_minus_repost"]["matched_posts"] > 0
    # The figures-only entry point uses the RQ1 JSON alone.
    (tmp_path / COVERAGE_RESULT).unlink()
    monkeypatch.setattr(rq1_synthetic, "draw_figures", lambda: draw(tmp_path))
    assert main(["rq1", "--figures-only"]) == 0
    for name in ("rq1_synthetic", "inference_coverage_synthetic"):
        for extension in ("png", "pdf"):
            assert (tmp_path / "figures" / f"{name}.{extension}").stat().st_size > 1000
