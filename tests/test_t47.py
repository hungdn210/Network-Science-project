from hashlib import sha256
import json
from subprocess import CompletedProcess
from sys import executable
from zipfile import ZipFile

import pytest

from wtad import cli, final
from wtad.config import PROJECT_ROOT


def test_final_lists_steps_and_resumes(monkeypatch, capsys):
    first, second = "israel_palestine", "russia_ukraine"
    commands = [f"python -m wtad {name}" for name in ("data", "pass1", "pass1-reconcile", "pass2", "follow-index")]
    commands += [
        f"python -m wtad {name} --topic {topic}"
        for name in ("proximity", "follow-only") for topic in (first, second)
    ]
    commands.append("python -m wtad topic-overlap")
    commands += [
        f"python -m wtad {name} --topic {topic}"
        for name in ("network-description", "follow-null", "follow-exploratory") for topic in (first, second)
    ]
    commands += [
        f"python -m wtad follow-null-exploratory --topic {topic} --population {population}"
        for population in ("cohort", "all") for topic in (first, second)
    ]
    commands.append("python -m wtad comparison-extract")
    commands += [
        f"python -m wtad {name} --topic {topic}"
        for name in ("comparison", "comparison-null", "period-split") for topic in (first, second)
    ]
    commands += [f"python -m wtad follow-bridge-matched --topic {topic}" for topic in (first, second)]
    commands += ["python -m wtad follow-figures", "python scripts/topic_comparison.py",
                 "python scripts/rq1_plain_overlap.py --topic all --output results/plain_overlap.json",
                 "python -m wtad results-manifest"]

    monkeypatch.setattr(final, "_run_step", lambda *args: pytest.fail("A dry run must not run a step"))
    assert cli.main(["final", "--dry-run"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split("] ", 1)[1] for line in lines[:-4]] == commands
    assert "python -m wtad follow-communities --topic TOPIC --communities PATH.csv --runs PATH.csv" in lines[-4]
    assert all(f"{name} --topic TOPIC" in lines[-3] for name in ("live-support", "live-analysis", "live-exploratory"))
    assert "python scripts/live_gap_record.py" in lines[-2]
    assert "python -m wtad results-manifest" in lines[-1]

    start = f"follow-null-exploratory-all-{second}"
    assert cli.main(["final", "--dry-run", "--from", start]) == 0
    assert capsys.readouterr().out.splitlines() == lines[19:]


def test_final_stops_at_failed_step(monkeypatch, capsys):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return CompletedProcess(command, 2 if command[3] == "follow-index" else 0)

    monkeypatch.setattr(final.subprocess, "run", run)
    assert cli.main(["final", "--from", "pass2"]) == 1
    assert calls == [[executable, "-m", "wtad", name] for name in ("pass2", "follow-index")]
    output = capsys.readouterr()
    assert "[pass2] python -m wtad pass2" in output.out
    assert "[follow-index] python -m wtad follow-index" in output.out
    assert output.out.count(" minutes") == 2
    assert "follow-index failed" in output.err and "--from follow-index" in output.err


def _write(project, name, contents):
    path = project / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    return path


def _write_json(project, name, value):
    return _write(project, name, json.dumps(value).encode())


def test_compare_results_ignores_volatile_fields_and_reports_estimates(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "PROJECT_ROOT", tmp_path)
    baseline = tmp_path / "baseline"
    name = "follow_only_israel_palestine.json"
    before = {"generation": {"time": "first"}, "provenance": {"git": {"head": "aaa"}, "uv_lock_sha256": "x"}, "input_seconds": 1, "sampled_peak_duckdb_spill_bytes": 10,
              "chains": [{"seconds": {"trade": 1}, "peak_rss_bytes": 10, "estimate": 2.0}],
              "median_seconds": 3.0}
    after = {"elapsed_seconds": 5, "seconds_by_phase": {"build": 7}, "provenance": {"git": {"head": None}, "uv_lock_sha256": "x"},
             "chains": [{"seconds": {"score": 2}, "peak_rss_bytes": 11, "estimate": 2.000000001}],
             "median_seconds": 3.0}
    _write_json(baseline, name, before)
    _write_json(tmp_path, f"results/{name}", after)
    _write(tmp_path, "results/MANIFEST.json", b"ignored")
    _write(baseline, "MANIFEST.json", b"also ignored")
    command = ["compare-results", "--baseline", str(baseline)]
    assert cli.main(command) == 0
    assert capsys.readouterr().out == f"SAME {name}\n"

    after["chains"][0]["estimate"] = 2.1
    _write_json(tmp_path, f"results/{name}", after)
    _write_json(baseline, "missing.json", {})
    _write_json(tmp_path, "results/new.json", {})
    assert cli.main(command) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"DIFFERENT {name}", "  $.chains[0].estimate baseline=2.0 rebuilt=2.1",
        "MISSING missing.json", "NEW new.json",
    ]

    after["median_seconds"] = 3.5
    _write_json(tmp_path, f"results/{name}", after)
    assert cli.main(command) == 1
    assert "$.median_seconds baseline=3.0 rebuilt=3.5" in capsys.readouterr().out


def _manifest(project, names):
    artifacts = {name: {"sha256": sha256((project / name).read_bytes()).hexdigest()} for name in names}
    _write_json(project, "results/MANIFEST.json", {"schema_version": 1, "artifacts": artifacts})


@pytest.fixture
def submission(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "PROJECT_ROOT", tmp_path)
    sources = (
        ".gitattributes", ".gitignore", ".python-version", "Makefile", "README.md", "START_HERE.md",
        "analysis_plan.md", "pyproject.toml", "uv.lock", ".github/workflows/test.yml", "config/project.toml",
        "docs/notes.md", "docs/rebuild_carried_over.txt", "report/final/summary.md", "report/references.bib", "scripts/produce.py",
        "src/wtad/main.py", "tests/test_example.py", "tests/fixture/generate.py",
    )
    results = ("results/follow_only_israel_palestine.json", "results/follow_null_exploratory_all_israel_palestine.json",
               "results/follow_communities_russia_ukraine.json", "results/live_2026_israel_palestine.json",
               "results/comparison_israel_palestine.json", "results/period_split_russia_ukraine.json")
    figure = "figures/follow_rq1_null_contrasts_russia_ukraine_slide.png"
    for name in (*sources, figure):
        _write(tmp_path, name, b"")
    for name in results:
        _write_json(tmp_path, name, {"estimate": 3})
    _manifest(tmp_path, (*results, figure))
    for name in (
        "checkpoints/secret.md", "meetings/notes.md", "report/draft/old.md", "report/slides/talk.md",
        "docs/task_reports/T47.md", "config/paths.local.toml",
        "tests/.pytest_cache/secret.py", "src/wtad/__pycache__/secret.py", ".git/secret.py",
        "CONTRI" + "BUTIONS.md", "results/topic_overlap.json", "figures/follow_rq2_russia_ukraine.pdf",
    ):
        _write(tmp_path, name, _invented_identifier().encode())
    return tmp_path, sorted((*sources, *results, figure, "results/MANIFEST.json"))


def _invented_identifier():
    return "did:" + "plc:" + "a" * 24


def test_package_members_and_reproducible_bytes(submission, capsys):
    project, names = submission
    report = _write(project, "manuscript.pdf", b"%PDF-1.4\n")
    zip_path = project / "dist/wtad_submission.zip"
    assert cli.main(["package", "--dry-run"]) == 0
    assert capsys.readouterr().out.splitlines() == [f"{(project / name).stat().st_size:>10}  {name}" for name in names]
    assert not zip_path.exists()

    command = ["package", "--report", str(report)]
    assert cli.main(command) == 0
    first = zip_path.read_bytes()
    with ZipFile(zip_path) as archive:
        assert archive.namelist() == sorted([*names, "report/manuscript.pdf"])
        assert archive.read("report/manuscript.pdf") == report.read_bytes()
        assert all(info.date_time == (1980, 1, 1, 0, 0, 0) for info in archive.infolist())
    assert cli.main(command) == 0
    assert zip_path.read_bytes() == first


@pytest.mark.parametrize("name", ["docs/notes.md", "results/follow_only_israel_palestine.json", "tests/test_example.py"])
def test_package_privacy_check_names_only_the_file(submission, capsys, name):
    project, names = submission
    _write(project, name, json.dumps({"estimate": _invented_identifier()}).encode())
    _manifest(project, [member for member in names if member.startswith("figures/")
                        or member.startswith("results/") and member != "results/MANIFEST.json"])
    with pytest.raises(SystemExit) as failure:
        cli.main(["package"])
    assert failure.value.code == 1
    output = capsys.readouterr()
    assert output.err.endswith(f"public archive member: {name}\n") and not output.out
    assert _invented_identifier() not in output.err
    assert not (project / "dist/wtad_submission.zip").exists()


def test_package_refuses_wrong_hash_and_unknown_name(submission, capsys):
    project, names = submission
    result = "results/follow_only_israel_palestine.json"
    _write_json(project, result, {"estimate": 4})
    with pytest.raises(SystemExit) as failure:
        cli.main(["package", "--dry-run"])
    assert failure.value.code == 1
    assert f"checksum differs from the manifest: {result}" in capsys.readouterr().err

    unknown = "results/unknown.json"
    _write_json(project, unknown, {})
    _manifest(project, [result, unknown])
    with pytest.raises(SystemExit) as failure:
        cli.main(["package", "--dry-run"])
    assert failure.value.code == 1
    assert "unapproved public artifact" in capsys.readouterr().err


def test_real_repository_package_dry_run(monkeypatch, capsys):
    monkeypatch.setattr(cli, "PROJECT_ROOT", PROJECT_ROOT)
    assert cli.main(["package", "--dry-run"]) == 0
    printed = capsys.readouterr().out
    assert "results/MANIFEST.json" in printed
    assert "docs/rebuild_carried_over.txt" in printed
