import numpy as np
import pytest

from wtad import stance_model
from wtad.cli import main
from wtad.coding_roster import load_roster, sheet_name
from wtad.config import DataPaths, load_project
from wtad.pass1_state import run_lock
from wtad.stance_eval import CODERS, COLLAPSED_LABELS, DEV_RELIABILITY_STAGE, evaluate_labels, gate_g2, gate_input, validation_report
from wtad.stance_sheets import Settings, directories, publish_sample, split_development
from wtad.stance_synthetic import complete, run_synthetic
from wtad.stance_workflow import evaluate_sheets


TOPIC = "israel_palestine"
FEASIBILITY = {"topic": TOPIC, "predicted_minority_side": "B", "predicted_minority_accounts": 100,
               "matched_target_posts": 299, "primary_interval_half_width_percentage_points": 5}
OOF_PRECISION = {"A": {"numerator": 34, "denominator": 40}, "B": {"numerator": 32, "denominator": 40}}


def test_weighted_stance_statistics_and_abstention_denominators():
    report = evaluate_labels(["A", "B", "B", "neutral"], ["A", "B", "insufficient", "A"],
                             probabilities=[0.5, 0.5, 0.25, 0.25], strata=["one", "one", "two", "two"],
                             draws=100)
    assert report["confusion_matrix"] == [[2, 0, 0, 0, 0], [0, 2, 0, 0, 4], [0, 0, 0, 0, 0],
                                          [4, 0, 0, 0, 0], [0, 0, 0, 0, 0]]
    assert report["raw_agreement"]["estimate"] == pytest.approx(4 / 12)
    assert report["coverage"]["predicted"]["estimate"] == pytest.approx(8 / 12)
    assert report["majority_baseline"]["binary_reference_only"]["estimate"] == pytest.approx(6 / 8)
    precision = report["by_side"]["A"]["precision"]
    assert precision["estimate"] == pytest.approx(1 / 3)
    assert precision["sample_denominator"] == 2
    assert precision["effective_denominator"] == pytest.approx(36 / 20)
    assert precision["wilson_95"][0] < 1 / 3 < precision["wilson_95"][1]
    assert report["by_side"]["B"]["recall"]["denominator"] == 6
    assert report["kappa_reporting"]["status"] == "suppressed_sparse"
    assert report["kappa_reporting"]["triggering_prevalence"][CODERS[0]]["B"]["estimate"] == 2 / 4
    assert report["cohens_kappa"]["estimate"] is None
    assert report["specific_agreement"]["B"]["estimate"] == pytest.approx(4 / 8)
    assert report["raw_agreement"]["wilson_95"][0] < 4 / 12 < report["raw_agreement"]["wilson_95"][1]


def test_gate_rejects_cross_side_statistics_at_every_input_boundary():
    a = ["A"] * 20 + ["B"] * 20 + ["mixed"] * 20
    b = ["A"] * 12 + ["B"] * 8 + ["A"] * 8 + ["B"] * 12 + ["neutral"] * 20
    report = validation_report(a, b, topic=TOPIC, stage=DEV_RELIABILITY_STAGE, draws=100, seed=4)
    reliability = gate_input(report, OOF_PRECISION)
    feasibility = FEASIBILITY.copy()
    thresholds = load_project()["thresholds"]
    result = gate_g2(reliability, feasibility, thresholds)
    assert result["qualifies"]
    assert result["verified_so_far"] == {"B": 12}
    assert result["criteria"]["development_reliability"]["value"] == pytest.approx(.60)
    assert report["agreement"]["unweighted"]["kappa_reporting"]["status"] == "suppressed_sparse"
    assert result["criteria"]["matched_target_posts"] == {
        "value": 299, "threshold": 300, "pass": False, "scope": "eligible_subset"}
    for receiver in (reliability, reliability["kappa"], feasibility, thresholds, reliability["verified_so_far"],
                     reliability["oof_precision"], reliability["oof_precision"]["A"], reliability["oof_precision"]["B"]):
        receiver["cross_side_share"] = 0.31
        with pytest.raises(ValueError, match="unexpected fields: cross_side_share"):
            gate_g2(reliability, feasibility, thresholds)
        del receiver["cross_side_share"]
    assert not gate_g2(reliability, feasibility | {"predicted_minority_accounts": 99})["qualifies"]
    assert not gate_g2(reliability, feasibility | {"primary_interval_half_width_percentage_points": None})["qualifies"]
    assert not gate_g2(reliability | {"paired_users": 59}, feasibility, thresholds)["qualifies"]
    assert not gate_g2(reliability | {"kappa": reliability["kappa"] | {"estimate": .59}}, feasibility)["qualifies"]
    with pytest.raises(ValueError, match="double-coded development subset"):
        gate_input(report | {"stage": "heldout"}, OOF_PRECISION)

    labels = ["A"] * 40 + ["B"] * 10 + ["insufficient"] * 10
    teammate = labels.copy()
    teammate[-1] = "A"
    sparse = validation_report(labels, teammate, topic=TOPIC, stage=DEV_RELIABILITY_STAGE, draws=100, seed=4)
    agreement = sparse["agreement"]["collapsed"]["unweighted"]
    assert agreement["labels"] == list(COLLAPSED_LABELS)
    assert agreement["kappa_reporting"]["triggering_prevalence"][CODERS[1]]["not-assignable"]["numerator"] == 9
    assert agreement["specific_agreement"]["not-assignable"]["estimate"] == pytest.approx(18 / 19)
    gate = gate_g2(gate_input(sparse, OOF_PRECISION), feasibility, thresholds)
    assert gate["criteria"]["development_reliability"]["kappa_status"] == "suppressed_sparse"
    assert not gate["criteria"]["development_reliability"]["pass"]
    assert not gate["qualifies"]

    at_minimum = validation_report(labels, labels, topic=TOPIC, stage=DEV_RELIABILITY_STAGE, draws=100, seed=4)
    assert gate_g2(gate_input(at_minimum, OOF_PRECISION), feasibility, thresholds)["qualifies"]


@pytest.mark.parametrize(("hits", "total", "passes_point", "passes_lower"), [
    (32, 40, True, True), (75, 100, False, True), (8, 10, True, False), (0, 0, False, False),
])
def test_gate_requires_both_precision_thresholds_even_when_kappa_passes(hits, total, passes_point, passes_lower):
    labels = ["A"] * 20 + ["B"] * 20 + ["mixed"] * 20
    report = validation_report(labels, labels, topic=TOPIC, stage=DEV_RELIABILITY_STAGE, draws=40, seed=4)
    counts = {"numerator": hits, "denominator": total}
    reliability = gate_input(report, {"A": counts, "B": OOF_PRECISION["B"]})
    assert gate_g2(reliability, FEASIBILITY)["qualifies"]
    result = gate_g2(reliability, FEASIBILITY | {"predicted_minority_side": "tie"})
    precision = result["criteria"]["development_minority_precision"]
    measured = precision["by_side"]["A"]
    assert result["criteria"]["development_reliability"]["pass"]
    assert result["verified_so_far"] == {"A": 20, "B": 20}
    assert measured["denominator"] == total
    assert (measured["estimate"] is not None and measured["estimate"] >= precision["threshold"]) == passes_point
    bounds = measured["wilson_95"]
    assert (bounds is not None and bounds[0] >= precision["wilson_lower_threshold"]) == passes_lower
    assert result["qualifies"] == (passes_point and passes_lower)
    assert not gate_g2(gate_input(report, None), FEASIBILITY)["qualifies"]


def test_nested_oof_cutoffs_exclude_outer_validation_users(monkeypatch):
    labels = np.repeat(["A", "B", "mixed"], 12)
    users = np.arange(len(labels))
    folds = stance_model._development_folds(labels, users, 3, 42)
    seen = []

    class RecordingCutoffs:
        def __init__(self, reference, tuning_scores):
            assert labels[tuning_scores].tolist() == reference.tolist()
            self.tuning_scores = tuning_scores

        def classify(self, validation_scores):
            assert set(self.tuning_scores).isdisjoint(validation_scores)
            assert set(self.tuning_scores).union(validation_scores) == set(users)
            seen.extend(validation_scores)
            return labels[validation_scores]

    monkeypatch.setattr(stance_model, "_oof_scores", lambda text, *args: text)
    monkeypatch.setattr(stance_model, "select_thresholds", RecordingCutoffs)
    predictions = stance_model._nested_oof_predictions(users, labels, users, folds, users, 3, 3, 42)
    assert predictions.tolist() == labels.tolist()
    assert sorted(seen) == users.tolist()


def test_development_reliability_draw_is_seeded_and_uses_only_development_users():
    rows = [{"user": user} for user in range(100)]
    remainder, subset = split_development(rows, 60, 42)
    assert len(remainder) == 40 and len(subset) == 60
    assert {row["user"] for row in subset + remainder} == set(range(100))
    assert {row["user"] for row in subset} == {row["user"] for row in split_development(rows[::-1], 60, 42)[1]}
    assert subset != split_development(rows, 60, 43)[1]


def test_cli_refuses_missing_pass2_manifest_without_creating_outputs(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("WTAD_DATA_ROOT", str(tmp_path))
    with pytest.raises(SystemExit) as error:
        main(["stance-sheets", "--stage", "pilot"])
    assert error.value.code == 1
    assert "Missing pass-2 manifest" in capsys.readouterr().err
    assert not (tmp_path / "derived").exists()


def test_adjudication_and_edited_returns_do_not_change_saved_statistics(tmp_path):
    paths = DataPaths(tmp_path)
    _, key_dir = directories(paths, "pilot", TOPIC)
    rows = [{"user": i, "evidence_ids": [i + 100], "text": "=synthetic()" if i == 0 else "Synthetic.",
             "stratum": "other", "inclusion_probability": 1.0} for i in range(6)]
    names = load_roster()["pilot"]
    with run_lock(key_dir):
        publish_sample(paths, TOPIC, "pilot", "synthetic", rows, {}, names, 4)
    sheets, _ = directories(paths, "pilot", TOPIC)
    assert "'=synthetic()" in (sheets / sheet_name(names[CODERS[0]], "pilot", TOPIC)).read_text(encoding="utf-8-sig")
    complete(paths, "pilot", TOPIC, CODERS[0], lambda row: "A" if int(row["user"]) < 3 else "B")
    complete(paths, "pilot", TOPIC, CODERS[1], lambda row: "A" if int(row["user"]) < 2 else "B")
    settings = Settings.load()
    before = evaluate_sheets(paths, TOPIC, "pilot", settings)
    adjudication = key_dir / "adjudication.csv"
    adjudication.write_text("separate adjudication", encoding="utf-8")
    complete(paths, "pilot", TOPIC, CODERS[1], lambda row: "neutral")
    assert evaluate_sheets(paths, TOPIC, "pilot", settings) == before
    assert adjudication.read_text(encoding="utf-8") == "separate adjudication"


@pytest.mark.slow
def test_synthetic_stance_workflow():
    result = run_synthetic()
    assert result["heldout_users"] == 200
    assert result["interface_columns"] == ["user", "side", "confidence", "evidence_ids"]
    assert result["planted_binary_accuracy"] > .9
    assert result["controlled_agreement"] == pytest.approx(.8)
    assert result["controlled_kappa"]["estimate"] == pytest.approx(result["controlled_expected_kappa"])
    assert all(result["design_checks"].values())
    assert result["heldout_cap"]["posts_omitted"] > 0
    assert result["development_reliability_users"] == 60
    assert result["gate_qualifies"]
    assert result["gate_minority_precision"]["numerator"] > 0
    assert result["gate_minority_precision"]["pass"]
    assert 0 < result["gate_verified_so_far"] <= 60
    assert result["heldout_collapsed_kappa"]["estimate"] > .9
