from dataclasses import replace
import re

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tests.fixture.t49_comparison import EXPECTED
from tests.test_t48 import ACTOR, AUTHOR, IP, POST, outcome_inputs
from wtad import cli, comparison, comparison_null, follow_null, follow_null_exploratory as replay
from wtad.config import load_paths
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.results_manifest import write_manifest
from wtad.submission import _public_artifacts


@pytest.fixture
def comparison_fixture(outcome_inputs):
    project, _, _ = outcome_inputs
    directory = project.parent / "private/derived/comparison"
    reactions = directory / "reactions.parquet"
    rows = pq.read_table(reactions).to_pylist()
    for row in rows:
        actor = row["actor"] - ACTOR
        if row["layer"] == "reply":
            row["actor"] = ACTOR + actor - actor % 2
        if row["layer"] == "repost":
            row["actor"] = ACTOR + actor - actor % 2 + 1
    pq.write_table(pa.Table.from_pylist(rows), reactions)
    receipt = directory / "manifest.json"
    manifest = read_json(receipt)
    manifest["file_sha256"][reactions.name] = file_sha256(reactions)
    write_json(receipt, manifest)
    return project, comparison.run_comparison(IP, project=project)


def test_comparison_matches_before_split(comparison_fixture):
    _, published = comparison_fixture
    result = read_json(published)
    del result["generation"]
    assert result == EXPECTED


def test_comparison_null_observed_draws_and_public_output(comparison_fixture, monkeypatch, capsys):
    project, published = comparison_fixture
    reads = []
    parquet_rows = comparison.parquet_rows

    def counted_rows(path, columns):
        reads.append(path.name)
        return parquet_rows(path, columns)

    monkeypatch.setattr(comparison, "parquet_rows", counted_rows)
    digest = file_sha256(published)
    assert cli.main(["comparison-null", "--topic", IP]) == 0
    name = f"results/comparison_null_{IP}.json"
    assert capsys.readouterr().out == f"{name}\n"
    assert reads == ["posts.parquet", "reactions.parquet"]
    assert file_sha256(published) == digest
    output = project / name
    report = read_json(output)
    expected = read_json(published)
    assert report["status"] == "exploratory" and report["enumeration"]["passed"]
    assert report["generation"]["comparison_sha256"] == digest
    schedule = follow_null._DEFAULT_SCHEDULE
    for population in comparison.POPULATIONS:
        row = report[population]
        assert (row["reference_pairs"], row["rows"], row["columns"], row["edges"]) == (120, 121, 4, 242)
        assert row["observed_reference_undefined_pairs"] == 0
        for contrast, summary in row["contrasts"].items():
            saved = expected[population]["contrasts"][contrast]
            assert summary["pairs_of_posts"] == saved["pairs_of_posts"]
            for side in comparison_null.OUTCOMES:
                assert summary[side]["observed_gap"] == pytest.approx(saved[side]["estimate"], abs=1e-9, rel=0)
        assert len(row["chains"]) == schedule.chains
        for chain in row["chains"]:
            assert len(chain["draws"]) == schedule.draws
            for draw in chain["draws"]:
                assert draw["checks"] == dict.fromkeys(replay.CHECKS, True)
                for gap in draw["gaps"].values():
                    assert gap["difference"] == gap["topic"] - gap["other_posts"]

    raw = output.read_text(encoding="utf-8")
    identifiers = {str(AUTHOR), *(str(ACTOR + i) for i in range(121)),
                   *(str(POST + i) for i in (*range(130), *range(500, 620)))}
    assert identifiers.isdisjoint(re.findall(r"\d+", raw))
    assert not any(f'"{key}"' in raw for key in ("post_id", "user_id", "actor", "target_author", "text"))
    manifest = write_manifest(project)
    assert manifest[name]["provenance_sources"] == "producer"
    assert dict(_public_artifacts(project))[name] == output.read_bytes()


@pytest.mark.parametrize("field", ["topic", "other_posts", "difference", "pairs_of_posts"])
def test_changed_comparison_stops_before_chains(comparison_fixture, monkeypatch, field):
    project, path = comparison_fixture
    published = read_json(path)
    contrast = published["same_authors"]["contrasts"]["reply_minus_repost"]
    if field == "pairs_of_posts":
        contrast[field] += 1
    else:
        contrast[field]["estimate"] += 1e-5
    write_json(path, published)
    monkeypatch.setattr(replay, "_run_chains", lambda *a: pytest.fail("The guards must run before either comparison"))
    with pytest.raises(ValueError, match="differ.*from the published comparison"):
        comparison_null.run_comparison_null(IP, project=project)
    assert not (project / "results" / f"comparison_null_{IP}.json").exists()


def test_identical_posts_and_missing_side(comparison_fixture, tmp_path, monkeypatch):
    project, path = comparison_fixture
    index, populations, _ = comparison._pairing_inputs(load_paths(project), IP, project)
    _, first, _, _, _ = populations["all_accounts"]
    published = read_json(path)["all_accounts"]["contrasts"]
    for row in published.values():
        row["other_posts"] = row["topic"]
        row["difference"]["estimate"] = 0.0
    data = comparison_null._prepare(index, "all_accounts", {p: p for p in first}, first, first,
                                    published, tmp_path / "mapped")
    schedule = replace(follow_null._DEFAULT_SCHEDULE, draws=4)

    def run_chains(worker, schedule, *inputs):
        seeds = np.random.SeedSequence(schedule.seed).spawn(schedule.chains)
        return [{"chain": i, "draws": worker(*inputs, schedule, seed)} for i, seed in enumerate(seeds)]

    monkeypatch.setattr(replay, "_run_chains", run_chains)
    enumeration = {"passed": True}
    original = data[0][0].read_bytes()
    report = comparison_null._report(schedule, enumeration, *data)
    for chain in report["chains"]:
        for draw in chain["draws"]:
            assert all(gap["difference"] == 0 for gap in draw["gaps"].values())

    missing = "reply_minus_repost"
    _, _, cells, observed, _, _ = data
    cells[missing, "other_posts"] = replay._cells({}, {}, ("reply", "repost"))
    observed[missing, "other_posts"] = None
    comparison_null._add_differences(observed)
    report = comparison_null._report(schedule, enumeration, *data)
    assert data[0][0].read_bytes() == original
    for chain in report["chains"]:
        for draw in chain["draws"]:
            gap = draw["gaps"][missing]
            assert gap["topic"] is not None
            assert gap["other_posts"] is gap["difference"] is None
    summary = report["contrasts"][missing]["difference"]
    assert summary["observed_gap"] is summary["tail_probability"] is None
    assert not summary["validated"]
    assert "At least one planned draw has no gap." in summary["validation_reasons"]
