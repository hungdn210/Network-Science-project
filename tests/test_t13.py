from datetime import date, timedelta
from pathlib import Path
import shutil

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from scipy.stats import bootstrap

from wtad import s1
from wtad.agreement import kappa, kappa_interval
from wtad.config import PROJECT_ROOT
from wtad.core import run_core
from wtad.kappa_validation import validate_kappa
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.report_checker import check_report
from wtad.results_manifest import generation_record, write_manifest
from wtad.rq1_synthetic import synthetic_inputs


def test_real_s1_requires_a_blinded_topic_decision(tmp_path):
    (tmp_path / "config").mkdir()
    shutil.copyfile(PROJECT_ROOT / "config/project.toml", tmp_path / "config/project.toml")
    (tmp_path / "analysis_plan.md").write_text("FROZEN 2026-12-06\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="dated blinded G2 topic decision"):
        s1.run_s1(synthetic=False, topic="israel_palestine", project=tmp_path, command="test")
    assert not (tmp_path / "results").exists()


def test_s1_recovers_shift_and_uses_only_pre_event_placebo_bins():
    event, weeks, comparison, placebos = s1.settings(PROJECT_ROOT)
    assert (weeks, comparison, placebos) == (12, 4, [date(2023, 8, 12), date(2023, 9, 9)])
    interactions, labels = s1.synthetic_inputs(event, weeks, comparison, placebos)
    interactions.append(interactions[-1] | {"time_kind": "source_post"})
    interactions.append(interactions[-2] | {"time": s1._clock(event + 12 * s1.WEEK)})
    result = s1.estimate(interactions, labels, event, weeks, comparison, placebos)
    assert result["fixed_panel_accounts"] == 48
    assert "No causal claim" in result["interpretation"]
    for window in result["windows"]["placebos"]:
        assert date.fromisoformat(window["end_exclusive"]) - timedelta(days=1) < event
    for layer, planted in s1.PLANTED.items():
        bins = result["weekly"]["fixed_panel"][layer]
        assert [item["week"] for item in bins] == list(range(-12, 12))
        assert all(item["events"] == 480 and item["dyadic_ci95"] for item in bins)
        assert all(item["events"] == 540 and item["dyadic_ci95"]
                   for item in result["weekly"]["all_active_labelled"][layer])
        for name, rows in result["event_contrast"].items():
            row = rows[layer]
            parts = row["components_pp"]
            assert parts["how_active_users_behave"] == pytest.approx(100 * planted)
            assert parts["who_is_active"] + parts["how_active_users_behave"] == pytest.approx(row["change_pp"])
            assert bool(parts["entry_exit"]) == (name == "all_active_labelled")
        for placebo in result["placebos"].values():
            for rows in placebo.values():
                row = rows[layer]
                assert row["change_pp"] == 0
                assert row["dyadic_ci95_pp"][0] <= 0 <= row["dyadic_ci95_pp"][1]


def test_s1_rejects_overlapping_placebo(tmp_path):
    (tmp_path / "config").mkdir()
    text = (PROJECT_ROOT / "config/project.toml").read_text(encoding="utf-8")
    (tmp_path / "config/project.toml").write_text(text.replace("2023-09-09", "2023-09-16"), encoding="utf-8")
    with pytest.raises(ValueError, match="entirely pre-event"):
        s1.settings(tmp_path)


def test_s1_decomposition_separates_changing_weights_and_rates():
    pre = [(1, 3, 0), (1, 3, 0), (1, 4, 0), (2, 3, 1)]
    post = [(1, 3, 0), (2, 3, 1), (2, 4, 1), (2, 5, 0)]
    row = s1._decompose(pre, post)
    assert row["change_pp"] == 25
    assert row["components_pp"] == pytest.approx({
        "who_is_active": 100 * .5 * (1 + 2 / 3) / 2, "entry_exit": 0,
        "persistent_sender_event_weights": 100 * .5 * (1 + 2 / 3) / 2,
        "how_active_users_behave": 100 * .5 * (2 / 3 - 1),
    })


def test_stochastic_kappa_validation_small():
    result = validate_kappa(replications=48, bootstrap_draws=60)
    for row in result["rows"]:
        assert row["paired_bca"]["replications"] == row["paired_percentile"]["replications"]
        assert (row["paired_bca_at_minimum_category_count"]["replications"]
                == row["paired_percentile_by_minimum_category_count"]["10"]["replications"])
        assert abs(row["population_kappa"] - row["mean_kappa"]) < .12 or "sparse" in row["scenario"]
        if "sparse_rule_wilson" in row:
            assert row["paired_percentile_by_minimum_category_count"]["10"]["replications"] == 0
            raw, negative, positive = row["sparse_rule_wilson"].values()
            assert raw["replications"] == negative["defined_intervals"] == 48
            assert positive["defined_intervals"] < raw["defined_intervals"]
            assert positive["coverage_given_defined"] > positive["coverage"]
        assert row["bias_mc_se"] > 0
        assert row["projected_bonferroni_clopper_pearson"]["coverage"] >= .95
    sparse = next(row for row in result["rows"] if row["scenario"].endswith("sparse"))
    assert 0 < sparse["defined_estimates"] < 48
    assert sparse["paired_percentile"]["coverage"] < .5
    assert {(row["scenario"], row["sample_size"]) for row in result["rows"]} >= {
        ("rq2_position", 80), ("rq2_position", 160), ("stance_heldout", 200),
    }


def test_kappa_bca_matches_scipy_on_paired_rows():
    matrix = np.array([[24, 5, 3], [4, 19, 5], [1, 4, 15]])
    a, b = np.unravel_index(np.repeat(np.arange(matrix.size), matrix.ravel()), matrix.shape)

    def statistic(first, second):
        return kappa(np.bincount(3 * first + second, minlength=9).reshape(matrix.shape))

    reference = bootstrap((a, b), statistic, paired=True, vectorized=False, n_resamples=1500, method="BCa", rng=42)
    actual = kappa_interval(matrix, reference.bootstrap_distribution)
    assert actual["bootstrap_method"] == "bca"
    np.testing.assert_allclose(actual["bootstrap_95"], reference.confidence_interval, rtol=0, atol=1e-12)


def test_weighted_kappa_bca_matches_scipy_with_a_fixed_census_stratum():
    first = np.array([[18, 4], [5, 9]])
    second = np.array([[6, 1], [4, 15]])
    census = np.array([[3, 2], [1, 1]])
    weights = (2, 4)
    groups = tuple(np.repeat(np.arange(counts.size), counts.ravel()) for counts in (first, second))

    def statistic(group_a, group_b):
        # Keep the stratum totals fixed when SciPy deletes an item from one stratum.
        matrix = census.copy().astype(float)
        for group, original, weight in zip((group_a, group_b), groups, weights, strict=True):
            matrix += (weight * len(original) / len(group)) * np.bincount(group, minlength=4).reshape(2, 2)
        return kappa(matrix)

    reference = bootstrap(groups, statistic, vectorized=False, n_resamples=1500, method="BCa", rng=42)
    matrix = census + 2 * first + 4 * second
    actual = kappa_interval(matrix, reference.bootstrap_distribution,
                            sampled_strata=list(zip((first, second), weights, strict=True)))
    np.testing.assert_allclose(actual["bootstrap_95"], reference.confidence_interval, rtol=0, atol=1e-12)


def test_manifest_and_both_report_formats(tmp_path):
    for name in ("config", "results", "figures"):
        (tmp_path / name).mkdir()
    (tmp_path / "config/project.toml").write_text("[settings]\n", encoding="utf-8")
    generation = generation_record(tmp_path, "python -m wtad toy", pass1_reuse_key="reuse", pass2_manifest_sha256="pass2")
    result = tmp_path / "results/toy.json"
    write_json(result, {"effect_pp": -12.345, "interval": [1.234, 25.43], "events": 2395, "generation": generation})
    figure = tmp_path / "figures/toy.png"
    figure.write_bytes(b"toy figure")
    entries = write_manifest(tmp_path)
    assert set(entries) == {"results/toy.json", "figures/toy.png"}
    assert entries["results/toy.json"] == generation | {"sha256": file_sha256(result), "provenance_sources": "producer"}
    readback = read_json(tmp_path / "results/MANIFEST.json")
    assert readback["artifacts"]["figures/toy.png"]["sha256"] == file_sha256(figure)

    md, tex = (tmp_path / f"report.{ext}" for ext in ("md", "tex"))
    md.write_text("<!-- res-round: 2 -->\n**−12.35** pp {{res:toy.effect_pp}}, 2,395{{res:toy.events|0}}.",
                  encoding="utf-8")
    tex.write_text(r"Interval lower bound 1.23\res{toy.interval.0|2}.", encoding="utf-8")
    assert check_report(md, tmp_path) == (2, [])
    assert check_report(tex, tmp_path) == (1, [])
    md.write_text("-12.34{{res:toy.effect_pp|2}}. A raw figure: 25.43 and a rounded one: 1.23.",
                  encoding="utf-8")
    checked, issues = check_report(md, tmp_path)
    assert checked == 1
    assert issues == ["line 1: toy.effect_pp reports -12.34, expected -12.35",
                      "warning line 1: untagged result number 25.43 (toy.interval.1)",
                      "warning line 1: untagged result number 1.23 (toy.interval.0)"]
    tex.write_text(r"2\res{toy.interval.9|0} and \res{toy.effect_pp|2}", encoding="utf-8")
    assert len(check_report(tex, tmp_path)[1]) == 2
    result.write_bytes(result.read_bytes() + b"\n")
    assert check_report(md, tmp_path) == (0, ["stale artifact (SHA-256 mismatch): results/toy.json"])
    result.unlink()
    figure.write_bytes(b"updated toy figure")
    assert check_report(md, tmp_path) == (0, ["stale artifact (missing file): results/toy.json",
                                            "stale artifact (SHA-256 mismatch): figures/toy.png"])


def test_core_rebuilds_from_frozen_approved_interfaces(tmp_path, monkeypatch):
    import numpy as np

    monkeypatch.setenv("WTAD_DATA_ROOT", str(tmp_path))
    shutil.copytree(PROJECT_ROOT / "config", tmp_path / "config", ignore=shutil.ignore_patterns("paths.local.toml"))
    topic = "israel_palestine"
    stance_path = Path("approved.parquet")
    with pytest.raises(RuntimeError, match=r"(?s)FROZEN marker.*stance labels"):
        run_core(topic, stance_path, project=tmp_path)
    assert not (tmp_path / "results").exists()

    (tmp_path / "analysis_plan.md").write_text("FROZEN 2026-12-06\n", encoding="utf-8")
    events, stance = synthetic_inputs(np.random.default_rng(999))
    users = [{"user": row["user"], "evidence_post_ids": [row["evidence_post_ids"][0], 10_000, 10_001]} for row in stance]
    pq.write_table(pa.Table.from_pylist([row | {"evidence_ids": row["evidence_post_ids"]} for row in stance]),
                   tmp_path / stance_path)
    source = tmp_path / "derived/pass2"
    source.mkdir(parents=True)
    interactions_path = source / f"interactions_{topic}.parquet"
    users_path = source / f"users_{topic}.parquet"
    pq.write_table(pa.Table.from_pylist(events), interactions_path)
    pq.write_table(pa.Table.from_pylist(users), users_path)
    manifest = source / "pass2_manifest.json"
    write_json(manifest, {
        "scope": "full", "source_directory": "pass1", "primary_k": 3, "pass1_reuse_key": "toy-pass1",
        "private_output_bytes": {"interfaces": {path.name: path.stat().st_size for path in (interactions_path, users_path)}},
    })
    run_core(topic, stance_path, project=tmp_path)
    result = read_json(tmp_path / "results/rq1.json")
    effect = result["pooled_pair_lpm"]["contrasts"]["reply_minus_repost"]
    assert effect["effect_pp"] > 0 and len(effect["ci95_pp"]) == 2
    assert result["generation"]["pass2_manifest_sha256"] == file_sha256(manifest)
    assert isinstance(result["mixing_by_cohort"]["common"]["reply"]["accounts_outside_cohort"], int)
