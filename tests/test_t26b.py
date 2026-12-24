"""Check the report scaffold against public aggregates and fixture output."""

import gzip
from functools import partial
import re

import pytest

from wtad import cli, report_checker
from wtad.config import PROJECT_ROOT, DataPaths
from wtad.follow_index import build_index, private_directory
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.proximity import refresh_proximity_aggregate
from wtad.results_manifest import generation_record, write_manifest

IP = "israel_palestine"
RU = "russia_ukraine"


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = tmp_path / "project"
    (project / "config").mkdir(parents=True)
    (project / "results").mkdir()
    (project / "config/pass2.toml").write_text("evidence_percent = 30\n", encoding="utf-8")
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)
    monkeypatch.setattr(report_checker, "check_report", partial(report_checker.check_report, project=project))
    return project


def test_config_tags_and_missing_mode(project, capsys):
    config = project / "config/pass2.toml"
    write_json(project / "results/toy.json", {"trials": [{"effect": 2}, {"effect": 3.145}], "interval": None})
    write_manifest(project)
    source = project / "draft.md"
    source.write_text("Reserve 30%{{cfg:pass2.evidence_percent|0}}. "
                      "Latest {{res:toy.trials.-1.effect|2|value}}. "
                      "Interval {{res:toy.interval.0|2|value-or-na}}. "
                      "Pending {{res:incoming.effect|2|value}}.", encoding="utf-8")
    output = project / "render.md"
    assert cli.main(["check-report", str(source), "--render", str(output)]) == 1
    assert not output.exists()
    assert cli.main(["check-report", str(source), "--allow-missing", "--render", str(output)]) == 0
    assert "0 issues, 1 unresolved" in capsys.readouterr().out
    assert output.read_text(encoding="utf-8") == (
        "Reserve 30%. Latest 3.15. Interval NA. Pending {{res:incoming.effect|2|value}}.")
    source.write_text("Reserve 31%{{cfg:pass2.evidence_percent|0}}. Malformed {{res:toy.effect|x}}.",
                      encoding="utf-8")
    assert cli.main(["check-report", str(source), "--allow-missing"]) == 1
    errors = capsys.readouterr().err
    assert "reports 31, expected 30" in errors and "malformed result marker" in errors
    config.write_text("evidence_percent = 31\n", encoding="utf-8")
    assert cli.main(["check-report", str(source), "--allow-missing"]) == 1
    assert "config SHA-256 mismatch" in capsys.readouterr().err
    source.write_text("Interval {{res:toy.interval|2|value}}.", encoding="utf-8")
    assert cli.main(["check-report", str(source), "--allow-missing"]) == 1
    assert "value is not numeric" in capsys.readouterr().err
    (project / "results/toy.json").write_text("{}", encoding="utf-8")
    assert cli.main(["check-report", str(source), "--allow-missing"]) == 1
    assert "stale artifact" in capsys.readouterr().err


@pytest.mark.parametrize(("decision", "expected"), [
    (f"G2 PRIMARY {IP} 2026-12-08\nG2 REPLICATION {RU} 2026-12-08", {"two_topics", IP, RU}),
    (f"G2 PRIMARY {RU} 2026-12-08", {"one_topic", RU}),
    (f"G2 FOLLOW_ONLY {IP} 2026-12-08", {"follow_only"}),
])
def test_render_selects_frozen_branch(project, decision, expected):
    (project / "analysis_plan.md").write_text(f"FROZEN 2026-12-07\n{decision}\n", encoding="utf-8")
    write_json(project / "results/toy.json", {"n": 17})
    write_manifest(project)
    source = project / "source.md"
    source.write_text("".join(f"<!-- results-when: {branch} -->\n{branch} {{{{res:toy.n|0|value}}}}\n"
                              "<!-- /results-when -->\n"
                              for branch in ("two_topics", "one_topic", "follow_only", IP, RU, "s1")),
                      encoding="utf-8")
    output = project / "render.md"
    assert report_checker.check_report(source, render_to=output) == (len(expected), [])
    assert set(output.read_text(encoding="utf-8").splitlines()) == {f"{name} 17" for name in expected}


def test_follow_count_refresh_matches_private_fixture_manifest(project, tmp_path, monkeypatch):
    paths = DataPaths(tmp_path / "data")
    monkeypatch.setenv("WTAD_DATA_ROOT", str(paths.root))
    paths.raw.mkdir(parents=True)
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        stream.write("1,2\n1,2\n1,1\n2,1\n2,3\n")
    build_index(paths, project)
    index = private_directory(paths, project) / "index/manifest.json"
    path = project / f"results/proximity_feasibility_{IP}.json"
    generation = generation_record(project, "fixture proximity", config_names=("pass2.toml",))
    original = {"topic": IP, "version": 2, "index_manifest_sha256": file_sha256(index),
                "public_fixture_count": 57, "generation": generation}
    write_json(path, original)
    write_manifest(project)
    assert cli.main(["proximity", "--topic", IP, "--aggregate-only"]) == 0
    result = read_json(path)
    assert result["public_fixture_count"] == 57
    assert result["follow_index_edges"] == 3
    assert result["generation"]["base_generating_command"] == "fixture proximity"
    source = project / "source.md"
    source.write_text(f"{{{{res:proximity_feasibility_{IP}.follow_index_edges|0|value}}}}", encoding="utf-8")
    assert report_checker.check_report(source) == (1, [])
    index.write_bytes(index.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="differs from the current follow index"):
        refresh_proximity_aggregate(paths, IP, project)
    assert read_json(path) == result


def test_figure_command_renders_public_fixtures(tmp_path):
    assert cli.main(["figures", "--fixtures", "--output-dir", str(tmp_path)]) == 0
    stems = {"rq1_fixtures", "rq2_decomposition_fixtures", "null_diagnostics_fixtures",
             "rq3_removal_fixtures", "s1_weekly", "s2_benchmark", "sensitivity_fixtures"}
    assert {p.stem for p in tmp_path.iterdir()} == stems
    for stem in stems:
        assert (tmp_path / f"{stem}.pdf").read_bytes().startswith(b"%PDF-")
        assert (tmp_path / f"{stem}.png").read_bytes().startswith(b"\x89PNG")


def test_stance_eval_exports_aggregates_only_when_requested(project, tmp_path, monkeypatch):
    from wtad import stance_workflow

    data = tmp_path / "data"
    monkeypatch.setenv("WTAD_DATA_ROOT", str(data))
    monkeypatch.setattr(stance_workflow, "PROJECT_ROOT", project)
    (project / "config/stance.toml").write_text("", encoding="utf-8")
    (project / "config/coders.toml").write_text("", encoding="utf-8")
    keys = data / "derived/stance_keys/heldout" / IP
    keys.mkdir(parents=True)
    write_json(keys / "sample.json", {"private_sample": True})
    (keys / "pre_adjudication.csv").write_text("private fixture labels", encoding="utf-8")
    aggregate = {"topic": IP, "stage": "heldout", "agreement": {"sample_size": 12}}
    monkeypatch.setattr(stance_workflow, "evaluate_sheets", lambda *args, **kwargs: aggregate)
    args = ["stance-eval", "--stage", "heldout", "--topic", IP]
    result = project / f"results/stance_validation_{IP}_heldout.json"
    assert cli.main(args) == 0 and not result.exists()
    assert cli.main([*args, "--publish"]) == 0
    saved = read_json(result)
    assert saved == aggregate | {"generation": saved["generation"]}
    assert saved["generation"]["labels_sha256"] == file_sha256(keys / "pre_adjudication.csv")


def test_new_citation_keys_are_present_used_and_verified():
    bib = (PROJECT_ROOT / "report/references.bib").read_text(encoding="utf-8")
    methods = (PROJECT_ROOT / "report/draft/methods.md").read_text(encoding="utf-8")
    audit = (PROJECT_ROOT / "report/references_verification.md").read_text(encoding="utf-8")
    for key in ("cohen1960", "efron1987", "kish1965", "holm1979"):
        assert len(re.findall(rf"^@\w+\{{{key},", bib, re.MULTILINE)) == 1
        assert f"@{key}" in methods
        assert re.search(rf"^\| `{key}` .*Accessed .*\| VERIFIED \|$", audit, re.MULTILINE)
    assert "[[CITE" not in methods

def test_reviewed_warnings_do_not_block_render(project, capsys):
    write_json(project / "results/toy.json", {"effect": 3.145, "other": 7.25})
    write_manifest(project)
    source = project / "draft.md"
    source.write_text("Effect 3.15{{res:toy.effect|2}} and a coincidence 7.25.", encoding="utf-8")
    output = project / "render.md"
    assert cli.main(["check-report", str(source), "--render", str(output)]) == 1
    assert not output.exists()
    assert cli.main(["check-report", str(source), "--allow-warnings", "--render", str(output)]) == 0
    captured = capsys.readouterr()
    assert "untagged result number 7.25" in captured.err and "0 issues, 1 reviewed warnings" in captured.out
    assert output.read_text(encoding="utf-8") == "Effect 3.15 and a coincidence 7.25."
    source.write_text("Effect 3.14{{res:toy.effect|2}} and 7.25.", encoding="utf-8")
    assert cli.main(["check-report", str(source), "--allow-warnings"]) == 1
