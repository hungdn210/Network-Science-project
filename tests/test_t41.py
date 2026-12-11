"""Check topic overlap and Nicola's brief with invented inputs."""

from copy import deepcopy
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from scripts import topic_comparison as brief
from tests.test_t33 import APPROVED
from wtad import cli, follow_only, topic_overlap


IP, RU = brief.TOPICS
PROJECT = Path(__file__).resolve().parents[1]


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def overlap_project(tmp_path, monkeypatch):
    (tmp_path / "analysis_plan.md").write_text(APPROVED, encoding="utf-8")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/pass2.toml").write_text("", encoding="utf-8")
    (tmp_path / "results").mkdir()
    inputs = {
        IP: {
            "reply": [(1, 2, 101), (1, 2, 101), (2, 1, 102), (1, 3, 103), (4, 2, 104), (9, 9, 110)],
            "repost": [(3, 2, 101), (2, 1, 102), (2, 3, 103), (4, 2, 104), (9, 9, 110)],
            "quote": [(3, 1, 105), (1, 2, 101), (9, 9, 110)],
        },
        RU: {
            "reply": [(1, 2, 101), (5, 1, 106), (2, 5, 107)],
            "repost": [(5, 2, 101), (5, 1, 106), (1, 5, 107)],
            "quote": [(5, 1, 106), (2, 5, 107)],
        },
    }
    for topic, layers in inputs.items():
        events = [{"actor": a, "target_author": b, "target_post_id": post, "layer": layer}
                  for layer, rows in layers.items() for a, b, post in rows]
        pq.write_table(pa.Table.from_pylist(events), tmp_path / f"{topic}_events.parquet")
        pairs = {(row["actor"], row["target_author"]) for row in events}
        scores = [{"actor": a, "target_author": b, "overlap_percentile": None if (a, b) == (1, 3) else 0.6,
                   **dict.fromkeys((follow_only.PRIMARY, *follow_only.ROBUSTNESS_STRATA), "near")}
                  for a, b in sorted(pairs)]
        pq.write_table(pa.Table.from_pylist(scores), tmp_path / f"{topic}_pairs.parquet")
        matched = 2 if topic == IP else 3
        write_json(tmp_path / "results" / f"follow_only_{topic}.json",
                   {"common_cohort_accounts": 3, "rq1": {"primary": {"posts": matched, "authors": matched}}})
    monkeypatch.setattr(cli, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(topic_overlap, "load_paths", lambda project: project)
    monkeypatch.setattr(follow_only, "require_retained_interfaces", lambda paths, topic, **kw:
                        (paths / f"{topic}_events.parquet", None, None, "test-pass2", "test-pass1"))
    monkeypatch.setattr(follow_only, "require_proximity", lambda paths, topic, project, digest:
                        (paths / f"{topic}_pairs.parquet", {"pairs_sha256": "test-pairs"}))
    return tmp_path / "results"


def test_topic_overlap_counts(overlap_project):
    assert cli.main(["topic-overlap"]) == 0
    output = json.loads((overlap_project / "topic_overlap.json").read_bytes())
    assert output["status"] == "descriptive"
    assert output["generation"]["generating_command"] == "python -m wtad topic-overlap"
    assert output["topics"] == {
        IP: {"accounts": 3, "posts": 2, "authors": 2, "directed_pairs": 6},
        RU: {"accounts": 3, "posts": 3, "authors": 3, "directed_pairs": 5},
    }
    assert output["intersection"] == {"accounts": 2, "posts": 1, "authors": 2, "directed_pairs": 1}


@pytest.mark.parametrize("field", ["accounts", "posts", "authors"])
def test_topic_overlap_guard(overlap_project, field, capsys):
    published = overlap_project / f"follow_only_{RU}.json"
    result = json.loads(published.read_bytes())
    if field == "accounts":
        result["common_cohort_accounts"] += 1
    else:
        result["rq1"]["primary"][field] += 1
    write_json(published, result)
    with pytest.raises(SystemExit) as stopped:
        cli.main(["topic-overlap"])
    assert stopped.value.code == 1
    assert f"{field.capitalize()} count differs from {published.name}" in capsys.readouterr().err
    assert not (overlap_project / "topic_overlap.json").exists()


@pytest.fixture
def brief_project(tmp_path):
    (tmp_path / "results").mkdir()
    (tmp_path / "docs").mkdir()
    result = {}

    def row(posts, estimate):
        return {"posts": posts, "authors": posts // 4, "estimate": estimate,
                "author_bootstrap_pp": {"interval95": [estimate - 0.7, estimate + 0.9]},
                "leave_one_target_author_out": {"max_absolute_change_pp": 0.69, "posts_removed": 12}}

    def null(observed, p):
        return {"observed_gap": observed, "null_interval_95": [-0.8, 0.9],
                "tail_probability": p, "validated": True}

    for i, topic in enumerate((IP, RU)):
        primary = row(2345 - 700 * i, -1.25 - i)
        primary["author_bootstrap_pp"]["interval95"] = [-2.5 - 2 * i, -0.5 + i]
        main_folds, extra_folds = [], []
        for j in range(2):
            main_folds.append({"removal_curve": [{"removed_percent": 1,
                "targeted_retained_share": (0.62, 0.61)[j], "high_degree_retained_share": (0.72, 0.714)[j],
                "matched_random": {"mean": (0.91, 0.94)[j], "final_target_cells": 1}}]})
            extra_folds.append({"removal_curve": [{"removed_percent": 1, "high_overlap": {
                "targeted_retained_share": (0.76, 0.83)[j], "high_degree_retained_share": (0.79, 0.81)[j],
            }}], "persistence": {"spearman": 0.64 - i * 0.3}})
        result[f"follow_only_{topic}.json"] = {
            "common_cohort_accounts": 4321 - 1500 * i,
            "rq1": {"primary": primary, "tier_b": row(743, -0.73),
                    "secondary": {"quote_minus_repost": row(341, -3.18), "reply_minus_quote": row(286, 2.14)},
                    "robustness": {"all_retained": row(5320, -0.71), "snapshot_window": row(609, -0.11),
                                   "exclusive_reactors": row(768, -0.19)}},
            "rq2": {"low_overlap_bridges": {"fold_orders": main_folds}, "concentration": {
                "top_percent": [1, 10], "senders": {"top_share": [0.13, 0.36], "gini": 0.46},
                "recipients": {"top_share": [0.19, 0.42], "gini": 0.53},
                "both_roles": {"top_share": [0.16, 0.39], "gini": 0.51}}},
        }
        result[f"follow_null_{topic}.json"] = null(-1.56 - i, 0.12)
        result[f"follow_null_exploratory_{topic}.json"] = {
            "contrasts": {"quote_minus_repost": null(-3.24, 0.002), "reply_minus_quote": null(3.64, 0.003),
                          "tier_b": null(-0.75, 0.23)},
        }
        result[f"follow_exploratory_{topic}.json"] = {
            "rq1": {"post_fixed_effect": row(1221, -1.67)},
            "rq1_quote_minus_repost": {"post_fixed_effect": row(341, -3.32)},
            "rq2": {"fold_orders": extra_folds},
        }
        for key in ("all_retained", "snapshot_window", "exclusive_reactors"):
            check = result[f"follow_only_{topic}.json"]["rq1"]["robustness"][key]
            for field in ("authors", "leave_one_target_author_out"):
                check.pop(field)
        for fixed in (result[f"follow_exploratory_{topic}.json"]["rq1"],
                      result[f"follow_exploratory_{topic}.json"]["rq1_quote_minus_repost"]):
            for field in ("authors", "leave_one_target_author_out"):
                fixed["post_fixed_effect"].pop(field)
        rq1 = result[f"follow_only_{topic}.json"]["rq1"]
        for contrast in (rq1["tier_b"], *rq1["secondary"].values()):
            contrast.pop("authors")
    result["topic_overlap.json"] = {"intersection": {"accounts": 617, "posts": 341, "authors": 233}}
    for filename, payload in result.items():
        write_json(tmp_path / "results" / filename, payload)
    return tmp_path, result


def numeric_paths(value, path=()):
    if type(value) in (int, float):
        yield path, value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield from numeric_paths(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from numeric_paths(child, (*path, index))


def test_brief_reads_every_reported_number(brief_project):
    project, inputs = brief_project
    results = project / "results"
    original = brief.render(results)
    for filename, payload in inputs.items():
        for keys, value in numeric_paths(payload):
            if {"top_percent", "removed_percent", "observed_gap"} & set(keys):
                continue
            changed = deepcopy(payload)
            target = changed
            for key in keys[:-1]:
                target = target[key]
            target[keys[-1]] = value + (1 if type(value) is int else 0.11)
            write_json(results / filename, changed)
            assert brief.render(results) != original, (filename, keys)
        write_json(results / filename, payload)
    for topic in (IP, RU):
        filename = f"follow_only_{topic}.json"
        inputs[filename]["rq2"]["concentration"]["top_percent"][-1] = 12
        write_json(results / filename, inputs[filename])
    assert "Top 12%" in brief.render(results).decode()


def test_brief_format_check_and_optional_overlap(brief_project, capsys):
    project, _ = brief_project
    output = project / "docs/topic_comparison.md"
    assert brief.main(["--check"], project=project) == 1
    assert not output.exists()
    assert brief.main([], project=project) == 0
    first = output.read_bytes()
    document = first.decode()
    assert "| Accounts | 4,321 | 2,821 | 617 |" in document
    assert "| Reply − repost (primary test) | 2,345 | −1.25 | −2.50 to −0.50 | −0.80 to 0.90 | 0.12 |" in document
    assert "changes it by at most 1.50 points" in document
    assert "| Bridging accounts, distant | 38% (38% / 39%) |" in document
    assert "| Most connected accounts, distant | 28% |" in document
    assert "| Bridging accounts, close | 20% (24% / 17%) |" in document
    assert "< 0.01" in document
    assert "617 of the 2,821 Russia–Ukraine accounts" in document
    assert document.count("the gap is outside") == 2
    assert not any(line.count("|") > 10 for line in document.splitlines() if line.startswith("|"))
    assert brief.main([], project=project) == 0
    assert output.read_bytes() == first
    assert brief.main(["--check"], project=project) == 0
    (project / "results/topic_overlap.json").unlink()
    assert brief.main(["--check"], project=project) == 1
    assert output.read_bytes() == first
    assert "differs" in capsys.readouterr().err
    assert brief.main([], project=project) == 0
    assert "| In both |" not in output.read_bytes().decode()
    assert "topic_overlap.json` is missing" in output.read_bytes().decode()


@pytest.mark.parametrize("missing_key", [True, False])
def test_brief_missing_input(brief_project, missing_key, capsys):
    project, payloads = brief_project
    filename = f"follow_null_{RU}.json"
    path = project / "results" / filename
    if missing_key:
        del payloads[filename]["observed_gap"]
        write_json(path, payloads[filename])
    else:
        path.unlink()
    assert brief.main([], project=project) == 1
    error = capsys.readouterr().err
    assert filename in error
    assert ("Missing key 'observed_gap'" if missing_key else "Cannot read") in error
    assert not (project / "docs/topic_comparison.md").exists()


def test_committed_brief_matches_results():
    if not (PROJECT / "docs/topic_comparison.md").exists():
        pytest.skip("The comparison brief is missing")
    assert brief.main(["--check"], project=PROJECT) == 0
