from hashlib import sha256
import json

from wtad.rebuild import rebuild_check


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
