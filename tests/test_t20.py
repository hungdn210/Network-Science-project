from hashlib import sha256
import json
from pathlib import Path

import pytest

from wtad.rebuild import rebuild_check
from wtad.submission import ROOT_FILES, package_listing


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return {"bytes": path.stat().st_size, "sha256": sha256(path.read_bytes()).hexdigest()}


def test_rebuild_reports_missing_changed_and_extra_results(tmp_path, capsys):
    results = tmp_path / "rebuilt"
    correct = write(results / "rq1.json", '{"estimate": 1}\n')
    write(results / "rq2.json", '{"estimate": 2}\n')
    write(results / "extra.json", "{}\n")
    reference = tmp_path / "manifest.json"
    write(reference, json.dumps({"schema_version": 1, "artifacts": {
        "results/rq1.json": correct, "results/rq2.json": correct, "results/rq3.json": correct,
        "figures/.gitkeep": correct,
    }}))
    assert rebuild_check(reference, results) == 1
    output = capsys.readouterr().out
    for line in ("MATCH results/rq1.json", "CHANGED results/rq2.json", "MISSING results/rq3.json",
                 "UNMANIFESTED results/extra.json", "3 discrepancies"):
        assert line in output
    assert rebuild_check(reference, results, ["rq1.json"]) == 0


def test_synthetic_rebuild_checks_figure_bytes_and_inventory(tmp_path, capsys):
    results = tmp_path / "results"
    figures = tmp_path / "figures"
    record = write(results / "rq1_synthetic.json", "{}\n")
    figure = write(figures / "rq1_synthetic.png", "plot\n")
    reference = tmp_path / "manifest.json"
    write(reference, json.dumps({"schema_version": 1, "artifacts": {
        "results/rq1_synthetic.json": record, "results/rq1.json": record,
        "figures/rq1_synthetic.png": figure,
    }}))

    assert rebuild_check(reference, results, synthetic=True) == 0
    assert "1 expected results, 1 expected figures, 0 discrepancies" in capsys.readouterr().out
    write(figures / "rq1_synthetic.png", "different plot\n")
    write(figures / "extra_synthetic.pdf", "extra plot\n")
    assert rebuild_check(reference, results, synthetic=True) == 1
    output = capsys.readouterr().out
    for line in ("CHANGED figures/rq1_synthetic.png", "UNMANIFESTED figures/extra_synthetic.pdf", "2 discrepancies"):
        assert line in output


def test_package_checks_report_and_private_and_public_content(tmp_path, capsys):
    project = tmp_path / "project"
    for file in ROOT_FILES:
        write(project / file, "")
    write(project / "tests/fixture/__init__.py", "")
    write(project / "tests/fixture/generate.py", "")
    generated = write(project / "results/rq1.json", '{"estimate": 1}\n')
    write(project / "results/MANIFEST.json", json.dumps({
        "schema_version": 1, "artifacts": {"results/rq1.json": generated},
    }))
    report = Path("report/final.md")
    write(project / report, "Estimate 2{{res:rq1.estimate|0}}\n")
    staging = tmp_path / "staging"
    private = staging / "private"
    predictions = "derived-tables/stance_keys/model/israel_palestine/predictions.json"
    annotations = "annotations/coding_returns/topicality_israel_palestine.completed.csv"
    api = "api-samples/requests.csv"
    entries = {
        predictions: write(private / predictions, "{}\n"),
        annotations: write(private / annotations, f"display_id,text,topical_yes_no\np_{'0' * 64},,yes\n"),
        api: write(private / api, f"account_key,request_status\naccount_{'0' * 64},empty\n"),
    }
    inventory = private / "manifest.json"
    payload = {"schema_version": 1, "files": entries}
    write(inventory, json.dumps(payload))
    before = {path: path.read_bytes() for path in private.rglob("*") if path.is_file()}

    with pytest.raises(ValueError, match="not frozen"):
        package_listing(staging, report, project=project)
    assert package_listing(staging, report, allow_draft=True, project=project) == 0
    assert "[private] 4 files" in capsys.readouterr().out
    assert before == {path: path.read_bytes() for path in private.rglob("*") if path.is_file()}

    write(project / "analysis_plan.md", "FROZEN 2026-12-06\n")
    with pytest.raises(ValueError, match="check-report failed"):
        package_listing(staging, report, project=project)
    write(project / report, "Estimate 1{{res:rq1.estimate|0}}\n")
    assert package_listing(staging, report, project=project) == 0

    entries[annotations] = write(private / annotations,
                                 f"display_id,text,topical_yes_no\np_{'0' * 64},invented quotation,yes\n")
    with pytest.raises(ValueError, match="differs from the manifest"):
        package_listing(staging, report, project=project)
    write(inventory, json.dumps(payload))
    with pytest.raises(ValueError, match="Invalid private CSV value"):
        package_listing(staging, report, project=project)
    write(project / "docs/example.md", "An example account: " + "did:" + "plc:" + "a" * 24 + "\n")
    with pytest.raises(ValueError, match="Possible post text or identifier"):
        package_listing(staging, report, project=project)
