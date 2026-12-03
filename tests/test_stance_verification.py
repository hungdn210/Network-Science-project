import shutil

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from wtad.coding_roster import load_roster
from wtad.config import PROJECT_ROOT, DataPaths
from wtad.g2_feasibility import prediction_binding
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.rq1 import LAYERS
from wtad.stance_eval import CODERS
from wtad.stance_model import METHOD
from wtad.stance_sheets import directories, publish_sample, sample_keys
from wtad.stance_synthetic import complete, make_outputs
from wtad.stance_verification import run_verification


TOPIC = "israel_palestine"


@pytest.mark.parametrize("share, label_b, priority", [
    (None, "B", False), (0.5, "B", False), (0.5, "A", False), (0.5, "B", True), (0.5, "A", True),
])
def test_verification_uses_the_common_cohort_and_separate_supplementary_returns(
    tmp_path, monkeypatch, share, label_b, priority,
):
    project = tmp_path / "project"
    shutil.copytree(PROJECT_ROOT / "config", project / "config", ignore=shutil.ignore_patterns("paths.local.toml"))
    settings = project / "config/project.toml"
    settings.write_text(settings.read_text().replace("minimum_verified_minority_accounts = 100",
                                                    "minimum_verified_minority_accounts = 2"), encoding="utf-8")
    paths = DataPaths(tmp_path / "data")
    monkeypatch.setenv("WTAD_DATA_ROOT", str(paths.root))
    monkeypatch.setenv("WTAD_CODING_ROOT", str(paths.root))
    make_outputs(paths, size=30)
    plan = project / "analysis_plan.md"
    plan.write_text("FROZEN 2026-12-06\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="dated blinded G2 topic decision"):
        run_verification(TOPIC, project=project)
    plan.write_text(f"FROZEN 2026-12-06\nG2 PRIMARY {TOPIC} 2026-12-08\n", encoding="utf-8")
    edges = paths.derived / "pass2" / f"interactions_{TOPIC}.parquet"
    # B accounts 5–7 occur in the common cohort. Account 8 occurs only in replies.
    pq.write_table(pa.Table.from_pylist([
        {"actor": user, "target_author": 1 + user % 7, "target_post_id": 1 + user % 7, "layer": layer}
        for user in range(1, 8) for layer in LAYERS
    ] + [{"actor": 8, "target_author": 1, "target_post_id": 1, "layer": "reply"}]), edges)
    manifest_path = edges.with_name("pass2_manifest.json")
    manifest = read_json(manifest_path)
    manifest["private_output_bytes"]["interfaces"][edges.name] = edges.stat().st_size
    write_json(manifest_path, manifest)
    digest = file_sha256(manifest_path)
    roster = load_roster(project)
    model = paths.derived / "stance_keys/model" / TOPIC
    model.mkdir(parents=True)
    predictions = model / f"stance_{TOPIC}_{METHOD}.parquet"
    threshold_file = project / "config/stance_thresholds.toml"
    threshold_file.write_text(f'[{TOPIC}]\nstatus = "frozen"\n', encoding="utf-8")
    pq.write_table(pa.Table.from_pylist([
        {"user": user, "side": "A" if user <= 4 else "B", "evidence_ids": [user * 100]}
        for user in range(1, 9)
    ]), predictions)
    write_json(model / "predictions.json", prediction_binding(predictions, TOPIC, threshold_file, digest))
    for topic in (TOPIC, "russia_ukraine"):
        _, keys = directories(paths, "pilot", topic)
        keys.mkdir(parents=True)
        publish_sample(paths, topic, "pilot", digest,
                       [{"user": 7, "evidence_ids": [700], "text": "Invented", "stratum": "other",
                         "inclusion_probability": 1.0}], {}, roster["pilot"], 42)
    _, heldout = directories(paths, "heldout", TOPIC)
    heldout.mkdir(parents=True)
    sampled = {5: "B", 8: "B"}
    if priority:
        sampled.update({1: "A", 2: "A"})
    publish_sample(paths, TOPIC, "heldout", digest, [
        {"user": user, "side": side, "probability_a": 0.1 if side == "B" else 0.9,
         "evidence_ids": [user * 100], "text": "Invented", "stratum": f"outside:{side}:activity_1",
         "inclusion_probability": 0.5}
        for user, side in sampled.items()
    ], {}, roster["heldout"], 42, coder_b_share=share, minority_sides=("B",) if priority else None)
    from wtad.stance_sheets import Settings
    from wtad.stance_workflow import evaluate_sheets

    evaluate = Settings.load(project)
    complete(paths, "heldout", TOPIC, CODERS[0], lambda row: row["side"])
    complete(paths, "heldout", TOPIC, CODERS[1], lambda _: label_b)
    evaluate_sheets(paths, TOPIC, "heldout", evaluate)
    result = run_verification(TOPIC, 2, project=project)
    assert result["heldout_verified"] == {"B": int(label_b == "B")}
    assert result["pending_batch"] == "verify_0001"
    assert result["unsampled_accounts"] == 0
    for coder in CODERS:
        rows = sample_keys(paths, "verify_0001", TOPIC, coder)
        assert [row["user"] for row in rows] == ["6"]
    assert run_verification(TOPIC, 2, project=project) == result
    for coder in CODERS:
        complete(paths, "verify_0001", TOPIC, coder, lambda _: "B")
    result = run_verification(TOPIC, 2, project=project)
    assert result["passes_final_measurement"] == (label_b == "B")
    assert result["precision_pass"] == (label_b == "B")
    assert result["total_verified"] == {"B": 1 + int(label_b == "B")}
    assert result["pending_batch"] is None
    precision_a, precision_b = (result["heldout_precision"]["B"][coder] for coder in CODERS)
    assert precision_a["sample_denominator"] == 2
    assert precision_b["sample_denominator"] == (1 if share and not priority else 2)
    assert precision_a["denominator"] == precision_b["denominator"] == 4
