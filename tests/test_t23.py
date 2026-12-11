import gzip
import json
from math import log

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from wtad import cli, proximity, rq2, rq3, stance_workflow, rq2_decomposition as decomposition
from wtad.analysis_freeze import decision_lines, require_topic_decision
from wtad.config import DataPaths
from wtad.core import run_core
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.proximity import PRIMARY, STRATA, pair_strata
from wtad.rebuild import rebuild_check
from wtad.rq1 import Interaction, LAYERS
from wtad.rq2_stats import statistics
from wtad.submission import _public_artifacts

IP, RU = rq2.TOPICS


def fixture(tmp_path, monkeypatch):
    project = tmp_path / "project"
    paths = DataPaths(tmp_path / "private")
    (project / "config").mkdir(parents=True)
    (project / "config/pass2.toml").write_text("primary_threshold = 3\n", encoding="utf-8")
    paths.raw.mkdir(parents=True)
    interactions = paths.derived / "pass2"
    interactions.mkdir(parents=True)
    # IDs 0 and 2 are already encoded, and their follows to each other must
    # be removed in both directions. ID 4 occurs as a followee only.
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        stream.write("0,2\n2,0\n0,4\n2,4\n2,4\n0,8\n2,7\n3,7\n3,4\n5,0\n5,5\n")
    rows = [{"actor": a, "target_author": b, "target_post_id": b + 100, "layer": layer,
             "time": 202402010000, "time_kind": "source_post" if layer == "repost" else "action"}
            for a, b in ((0, 2), (2, 0), (3, 2), (4, 2), (9, 4), (0, 5)) for layer in LAYERS]
    interfaces = {}
    for topic, events in ((IP, rows), (RU, [row for row in rows if row["actor"] == 4])):
        edges = interactions / f"interactions_{topic}.parquet"
        users = interactions / f"users_{topic}.parquet"
        pq.write_table(pa.Table.from_pylist(events), edges)
        pq.write_table(pa.Table.from_pylist([{"user": a, "evidence_posts": 3}
                                             for a in (0, 2, 3, 4, 5, 9)]), users)
        interfaces.update({p.name: p.stat().st_size for p in (edges, users)})
    write_json(interactions / "pass2_manifest.json", {
        "scope": "full", "source_directory": "pass1", "primary_k": 3, "pass1_reuse_key": "fixture",
        "private_output_bytes": {"interfaces": interfaces},
    })
    monkeypatch.setenv("WTAD_DATA_ROOT", str(paths.root))
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)
    monkeypatch.setattr(proximity, "MIN_BIN_PAIRS", 3)
    return project, paths


def test_follow_cli_crosswalk_overlap_coverage_and_fallback(tmp_path, monkeypatch, capsys):
    project, paths = fixture(tmp_path, monkeypatch)
    assert cli.main(["follow-index"]) == 0
    index = json.loads(capsys.readouterr().out)
    assert index["full"] == {"edges": 9, "in_degree_factorial_sum": 10}
    assert cli.main(["follow-index"]) == 0
    assert json.loads(capsys.readouterr().out) == index
    assert cli.main(["proximity", "--topic", IP]) == 0
    receipt = json.loads(capsys.readouterr().out)
    aggregate = receipt["all_retained"]["pairs"]["pooled"]
    assert aggregate["pairs"] == 6
    assert aggregate["coverage"] == {"scorable": 3, "missing_one_list": 1, "missing_both_lists": 1,
                                     "empty_after_direct_edge_exclusion": 1}
    pair_path = paths.derived / "follow" / IP / "pairs.parquet"
    data = {(r["actor"], r["target_author"]): r for r in pq.read_table(pair_path).to_pylist()}
    row = data[0, 2]
    assert row["actor_followees"] == row["target_followees"] == 2
    assert row["common_followees"] == data[2, 0]["common_followees"] == 1
    assert row["overlap_percentile"] == pytest.approx(1 / 3)
    assert row["adamic_adar"] == pytest.approx(1 / log(3))
    assert row["jaccard"] == pytest.approx(1 / 3)
    assert row["trimmed_common_followees"] == 0
    assert row[PRIMARY] == "far"  # Both directions tie at their size-bin median.
    assert data[3, 2][PRIMARY] == "near"
    print(f"fixture: {index['full']}; {aggregate['coverage']}; median rule {row[PRIMARY]}")

    plan = project / "analysis_plan.md"
    plan.write_text(f"G2 FOLLOW_ONLY {IP} 2026-12-08\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="FROZEN marker"):
        run_core(IP, project=project, require_g2=True)
    plan.write_text(f"FROZEN 2026-12-07\nG2 FOLLOW_ONLY {IP} 2026-12-08\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="selected follow-only"):
        require_topic_decision(plan.read_text())
    with pytest.raises(RuntimeError, match="APPROVED"):
        run_core(IP, project=project, require_g2=True)
    plan.write_text(plan.read_text() + "## 13. Follow-only\nStatus: **APPROVED 2026-12-10.**\n", encoding="utf-8")
    run_core(IP, project=project, require_g2=True)
    result = read_json(project / "results" / f"follow_only_{IP}.json")
    assert result["branch"] == "follow_only"
    assert result["reply_minus_repost_far_share"] == 0
    assert result["same_post_contrasts"]["reply_minus_repost"]["mean_overlap_percentile"]["posts"] == 2
    assert result["layers"]["reply"]["scorable_pairs"] == 3
    assert sum(order["original_low_overlap_links"] for order in result["low_overlap_bridges"]["fold_orders"]) == 6


def test_proximity_publishes_aggregate_manifest_and_brief(tmp_path, monkeypatch, capsys):
    project, paths = fixture(tmp_path, monkeypatch)
    assert cli.main(["follow-index"]) == 0
    results = project / "results"
    manifest = results / "MANIFEST.json"
    index_digest = file_sha256(paths.derived / "follow/index/manifest.json")
    cohorts = ("all_retained", "retained_common_cohort", "evidence_eligible_common_cohort")
    filenames = []
    for topic in (IP, RU):
        assert cli.main(["proximity", "--topic", topic]) == 0
        published = results / f"proximity_feasibility_{topic}.json"
        filenames.append(published.name)
        public = read_json(published)
        private = read_json(paths.derived / "follow" / topic / "feasibility.json")
        assert set(public) == {"topic", "version", "primary_k", "index_manifest_sha256", "follow_index_edges",
                               "generation", *cohorts}
        assert public["follow_index_edges"] == private["follow_index_edges"] == 9
        assert public["topic"] == topic and public["primary_k"] == 3
        assert public["index_manifest_sha256"] == index_digest
        entry = read_json(manifest)["artifacts"][f"results/{published.name}"]
        assert entry["generating_command"] == f"python -m wtad proximity --topic {topic}"
        assert entry["sha256"] == file_sha256(published)
        assert entry["index_manifest_sha256"] == index_digest
        for name in cohorts:
            assert public[name] == private[name]
            by_layer = public[name]["pairs"]
            assert set(by_layer) == {*LAYERS, "pooled"}
            for counts in by_layer.values():
                assert set(counts) == {"pairs", "coverage", *STRATA}
                for field in ("coverage", PRIMARY, "overlap_tercile"):
                    assert sum(counts[field].values()) == counts["pairs"]
            for support in public[name]["same_post"].values():
                assert all(set(counts) == {"posts", "authors"} for counts in support.values())

    assert rebuild_check(manifest, results, filenames) == 0
    rebuild_output = capsys.readouterr().out.splitlines()[-1]
    assert "2 expected results, 0 discrepancies" in rebuild_output
    assert {name.split("/")[1] for name, _ in _public_artifacts(project)} == {"MANIFEST.json", *filenames}

    # The proximity lines render even while the independent CP1 inputs are pending.
    assert cli.main(["cp1-brief", "--results-dir", str(results)]) == 3
    brief = (project / "checkpoints/cp1_brief.md").read_text(encoding="utf-8")
    assert ("Israel–Palestine matched 4 posts across replies and reposts. In each layer, both strata "
            "had ≥1 reactor on 1 of those posts and ≥2 on 0. Scorable share of directed pairs was 50.00% (3 of 6).") in brief
    assert ("Russia–Ukraine matched 1 post across replies and reposts. In each layer, both strata "
            "had ≥1 reactor on 0 of those posts and ≥2 on 0. Scorable share of directed pairs was 0.00% (0 of 1). "
            "Russia–Ukraine supports only pair-level and pooled decompositions.") in brief
    assert cli.main(["cp1-brief", "--demo", "--results-dir", str(results)]) == 3
    demo = (project / "checkpoints/cp1_brief_demo.md").read_text(encoding="utf-8")
    assert "Design C feasibility before labelling" not in demo
    capsys.readouterr()
    print(rebuild_output)
    print(*(line for line in brief.splitlines() if "across replies and reposts" in line), sep="\n")


@pytest.mark.parametrize(("ip", "ru", "roles"), [
    (True, True, [f"PRIMARY {IP}", f"REPLICATION {RU}"]),
    (True, False, [f"PRIMARY {IP}"]), (False, True, [f"PRIMARY {RU}"]),
    (False, False, [f"FOLLOW_ONLY {IP}"]),
])
def test_g2_automatic_branches(ip, ru, roles):
    receipts = {topic: {"topic": topic, "qualifies": passes, "threshold_status": "frozen"}
                for topic, passes in ((IP, ip), (RU, ru))}
    assert decision_lines(receipts, "2026-12-08") == [f"G2 {role} 2026-12-08" for role in roles]
    print(*decision_lines(receipts, "2026-12-08"))


def test_completed_reliability_failure_triggers_follow_only_without_model(tmp_path, monkeypatch, capsys):
    project, paths = fixture(tmp_path, monkeypatch)
    monkeypatch.delenv("WTAD_CODING_ROOT", raising=False)
    monkeypatch.setattr(stance_workflow, "PROJECT_ROOT", project)
    (project / "analysis_plan.md").write_text("FROZEN 2026-12-07\n", encoding="utf-8")
    thresholds = {"status": "frozen", "minimum_development_reliability_users": 60,
                  "minimum_development_reliability_kappa": .60}
    monkeypatch.setattr(stance_workflow, "load_project", lambda: {"thresholds": thresholds})
    monkeypatch.setattr(stance_workflow, "evaluate_sheets", lambda *args, **kwargs: {})
    monkeypatch.setattr(stance_workflow, "gate_input", lambda *args: {
        "kappa": {"estimate": None, "bootstrap_method": "bca", "bootstrap_95": None},
        "paired_users": 60, "kappa_status": "suppressed_sparse"})
    for topic in (IP, RU):
        _, keys = stance_workflow.directories(paths, stance_workflow.DEV_RELIABILITY_STAGE, topic)
        keys.mkdir(parents=True)
        (keys / "pre_adjudication.csv").touch()
        result = stance_workflow.evaluate_gate(paths, topic, None, None, source=paths)
        assert result["qualifies"] is False
        assert not stance_workflow._model_directory(paths, topic).exists()
    capsys.readouterr()
    assert cli.main(["g2-decision", "--date", "2026-12-08"]) == 0
    assert capsys.readouterr().out.strip() == f"G2 FOLLOW_ONLY {IP} 2026-12-08"


def test_percentiles_coarsen_sparse_size_bins(monkeypatch):
    monkeypatch.setattr(proximity, "MIN_BIN_PAIRS", 4)
    rows = [{"actor_followees": k, "target_followees": k, "common_followees": count,
             "adamic_adar": None, "trimmed_common_followees": None, "jaccard": None}
            for k, count in ((1, 0), (1, 1), (1, 1), (1, 1), (2, 0), (2, 2))]
    bins = proximity.assign_strata(rows)[PRIMARY]
    assert bins["1:0:0"] == {"cuts": [1.], "reference_pairs": 4, "assigned_pairs": 4, "ties": [3]}
    assert bins["2:0:0"] == {"cuts": [1.], "reference_pairs": 6, "assigned_pairs": 2, "ties": [0]}
    assert rows[-1]["overlap_percentile"] == pytest.approx(11 / 12)
    assert [row[PRIMARY] for row in rows] == ["far"] * 5 + ["near"]


@pytest.mark.parametrize(("totals", "crossings", "expected"), [
    ([[80, 20], [20, 80]], [[60, 5], [15, 20]], (0.3, 0.3, 0)),
    ([[50, 50], [50, 50]], [[35, 25], [15, 15]], (0.3, 0, 0.3)),
    ([[40, 20, 40], [10, 70, 20]], [[26, 12, 32], [3, 42, 16]], (0.09, 0.0025, 0.0875)),
])
def test_kitagawa_plants_and_exactness(totals, crossings, expected):
    keys = ("delta", "composition", "within_stratum_rate")
    result = decomposition.kitagawa(totals, crossings, ("far", "near", "high")[:len(totals[0])])
    assert [result[key] for key in keys] == pytest.approx(expected)
    assert result["delta"] == pytest.approx(result["composition"] + result["within_stratum_rate"], abs=1e-15)
    print(dict(zip(keys, expected, strict=True)))


def test_ladder_support_and_delta_scores(monkeypatch):
    pairs = {(0, 1): "near", (0, 2): "far", (3, 1): "far", (4, 1): "near", (5, 2): "near"}
    labels = {0: "A", 1: "B", 2: "A", 3: "B", 4: "A", 5: "B"}
    edges = dict.fromkeys(LAYERS, ())
    edges["reply"] = [Interaction(a, b, "reply", b) for a, b in (*pairs, (0, 1))]
    edges["repost"] = [Interaction(a, b, "repost", b) for a, b in ((0, 2), (0, 1), (3, 1), (5, 2))]
    proximity = {p: (s, "low" if s == "far" else "high", s, s, s) for p, s in pairs.items()}
    original = decomposition.dyadic_intervals
    captured = []

    def intervals(endpoints, scores, estimates):
        captured.append((endpoints, scores, estimates))
        return original(endpoints, scores, estimates)

    monkeypatch.setattr(decomposition, "dyadic_intervals", intervals)
    variant = decomposition.decompose(edges, labels, proximity)[PRIMARY]
    pooled = variant["pooled_directed_pairs"]
    assert pooled["layers"]["reply"]["denominator"] == 5
    ladder = variant["same_post_ladder"]
    equal = ladder["estimates"]["equal_weight_within_post"]
    assert ladder["matched_posts"] == 2
    assert ladder["equal_weight_post_denominator"] == 2
    assert equal["layers"]["reply"]["denominator"] == pytest.approx(2)
    assert equal["delta"] == pytest.approx(1 / 12)
    assert equal["delta"] == pytest.approx(equal["composition"] + equal["within_stratum_rate"])
    assert variant["strict_same_post_supporting"]["posts"] == 0
    assert variant["strict_same_post_supporting"]["minimum_per_cell"] == 2
    assert len(pooled["dyadic_ci95"]["delta"]) == 2

    endpoints, scores, estimates = captured[0]
    assert scores[:, 0] == pytest.approx(scores[:, 1] + scores[:, 2], abs=1e-15)
    totals = np.array([[2., 3.], [2., 2.]])
    crossings = np.array([[0., 3.], [0., 2.]])
    step = 1e-6
    for index, pair in enumerate(endpoints):
        layer = int(index >= 5)
        stratum = int(pairs[pair] == "near")
        bump = np.zeros_like(totals)
        bump[layer, stratum] = step
        y = labels[pair[0]] != labels[pair[1]]
        changed = decomposition.kitagawa(totals + bump, crossings + y * bump, STRATA[PRIMARY])
        derivative = (np.array([changed[k] for k in ("delta", "composition", "within_stratum_rate")]) - estimates) / step
        assert derivative == pytest.approx(scores[index], abs=1e-7)
    missing_cell = decomposition.kitagawa([[2, 0], [1, 1]], [[1, 0], [1, 1]], ("far", "near"))
    assert missing_cell["delta"] == -.5
    assert missing_cell["composition"] is missing_cell["within_stratum_rate"] is None


def test_same_post_kitagawa_pools_before_decomposing():
    labels = {0: "A", 1: "A", 2: "B", 3: "A", 4: "B", 5: "A"}
    edges = {
        "reply": [Interaction(2, 0, "reply", 10), Interaction(2, 1, "reply", 11),
                  Interaction(5, 3, "reply", 12)],
        "repost": [Interaction(1, 0, "repost", 10), Interaction(4, 1, "repost", 11),
                   Interaction(2, 3, "repost", 12)],
        "quote": [],
    }
    proximity = {pair: (stratum, None, None, None, None) for pair, stratum in
                 {(2, 0): "far", (1, 0): "far", (2, 1): "near", (4, 1): "near",
                  (5, 3): None, (2, 3): "near"}.items()}
    ladder = decomposition.decompose(edges, labels, proximity)[PRIMARY]["same_post_ladder"]
    estimate = ladder["estimates"]["equal_weight_within_post"]
    assert ladder["labelled_matched_posts_before_follow_scoring"] == 3
    assert ladder["matched_posts"] == 2
    assert estimate["components_identified"]
    assert estimate["delta"] == estimate["within_stratum_rate"] == .5
    assert estimate["composition"] == 0


def test_stratified_coding_is_blind_and_keeps_controls(tmp_path):
    files = {name: tmp_path / f"{name}.parquet" for name in ("events", "sides", "users", "proximity")}
    pairs = [(0, 1), (0, 2), (0, 3), (0, 4), (0, 5)]
    rows = [{"actor": a, "target_author": b, "source_post_id": b + 50, "target_post_id": b + 100, "layer": "reply"}
            for a, b in pairs]
    pq.write_table(pa.Table.from_pylist(rows), files["events"])
    pq.write_table(pa.Table.from_pylist([{"user": i, "side": "B" if i in (1, 2) else "A",
                                         "confidence": 1., "evidence_ids": [i]} for i in range(6)]), files["sides"])
    pq.write_table(pa.Table.from_pylist([{"user": i, "evidence_posts": 3} for i in range(6)]), files["users"])
    pq.write_table(pa.Table.from_pylist([{"actor": a, "target_author": b, PRIMARY: s}
                                         for (a, b), s in zip(pairs, ("far", "near", "far", "near", None), strict=True)]),
                   files["proximity"])
    with duckdb.connect() as db:
        rq2._prepare_frame(db, files["events"], files["sides"], files["proximity"], files["users"], 3)
        sample, counts = rq2._draw_cells(db, IP, by_overlap=True)
    assert {row["cell"] for row in sample} == {"reply:A→B:far", "reply:A→B:near", "reply:within:far", "reply:within:near"}
    texts = dict(zip(("actor_text", "target_text"), ("Example", "Another example"), strict=True))
    sample = [row | texts | {"recovery_status": "recovered",
                             "actor_text_status": "recovered", "position": "other", "hostility": "no",
                             "context_sufficient": "yes"} for row in sample]
    keys = tmp_path / "keys"
    keys.mkdir()
    manifest = {"topic": IP, "teammate_mode": "half", "cells": counts, "overlap_stratified": True}
    from wtad.coding_roster import CODERS, load_roster, sheet_name

    names = load_roster()["rq2"]
    rq2._publish_sample(tmp_path / "sheets", keys, sample, manifest, names, rq2.load_coder_b_share())
    first, second = (rq2._read_csv(tmp_path / "sheets" / sheet_name(names[coder], "rq2", IP), rq2.SHEET_FIELDS)
                     for coder in CODERS)
    assert len(first) == 4 and len(second) == 2
    assert {"cell", PRIMARY, "actor"}.isdisjoint(first[0]) and {"cell", PRIMARY, "actor"}.isdisjoint(second[0])
    overlap = manifest["coder_b_subset"]["strata"]
    assert overlap.keys() == {row["cell"] for row in sample}
    assert all(item["population"] == 1 and item["inclusion_probability"] == .5 for item in overlap.values())
    rates = statistics(manifest, sample, [])["estimates"]
    assert rates["cross_minus_within_far"]["position"]["other"]["estimate"] == 0
    assert len(pair_strata(files["proximity"], (PRIMARY,))) == len(pairs)


def test_rq3_restricts_training_and_evaluation_links():
    labels = {a: "A" if a % 2 else "B" for a in range(12)}
    events = [Interaction(a, a + 1, "reply", a + 100) for a in range(11)]
    far = {(e.actor, e.target) for e in events[::2]}
    folds = rq3.split_folds(events, rq3.SEED)
    result = rq3.analyze_folds(folds, labels, random_draws=2, bootstrap_draws=0, far_pairs=far)
    assert sum(row["original_crossing_links"] for row in result["fold_orders"]) == len(far)
    for fold in folds:
        training = rq3.rank_training(fold, labels, far_pairs=far)
        assert training.total_degree.sum() == 2 * len(fold.events)
        assert training.cross_partners.sum() == 2 * sum((e.actor, e.target) in far for e in fold.events)
