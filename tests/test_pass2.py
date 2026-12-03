import builtins
import csv
from hashlib import md5
import io
import json
import os
from pathlib import Path
import shutil

import duckdb
import pyarrow.parquet as pq
import pytest

from tests.fixture.generate import _post, _quote, _reply, _repost
from tests.test_pass1 import fixture_git, prepare
from wtad import cli
from wtad.coding_roster import CODERS, load_roster, sheet_name
from wtad.config import PROJECT_ROOT, load_pass1
from wtad.pass1 import pass1_directory, run_pass1
from wtad.pass1_reconcile import reconcile
from wtad.pass1_state import PASS1_MODULES, CONFIG_FILES as PASS1_CONFIGS, read_json, write_json
from wtad.pass2 import CODE_FILES, CONFIG_FILES, Settings, run_pass2
from wtad.pass2_sheets import inclusion_probability, spreadsheet_text
from wtad.pass2_tables import raw_views
from wtad.pass2_text import mask, mismatch_kind


@pytest.fixture
def project(tmp_path):
    project = tmp_path / "report"
    for name in set((*PASS1_MODULES, *PASS1_CONFIGS, *CONFIG_FILES, *CODE_FILES, "uv.lock")):
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PROJECT_ROOT / name, target)
    fixture_git(project, "init", "--quiet", "--template=")
    return project


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def pass2_rows():
    seed = 20261130
    reserved, unreserved = [], []
    for post_id in range(100, 300):
        lower = int.from_bytes(md5(f"{seed}:{post_id}".encode()).digest()[8:], "little")
        (reserved if lower % 100 < 30 else unreserved).append(post_id)
    early, late, no_evidence, copy, dual, reply, collateral = unreserved[:7]
    rows = {
        "early": _post(early, 1, text="Gaza and Ukraine @42"),
        "late": _post(late, 2, date=202403050000, text="#FreeGaza and #StandWithUkraine"),
        "no_evidence": _post(no_evidence, 3, date=202403042359, text="#IsraelHamasWar and Ukraine"),
        "ordinary": _post(2, 0, text="An ordinary sentence."),
        "both_broad": _post(3, 0, text="A ceasefire."),
        "near_miss_both": _post(4, 0, text="Discussions of occupation."),
        "cutoff_just_before": _post(collateral, 3, date=202403042359, text="Gaza and Ukraine?"),
        "outside": _post(7, 2, date=202403190000, text="Gaza and Ukraine"),
    }
    for i, user in enumerate([0] * 5 + [1] * 3 + [2]):
        rows[f"evidence_{i}"] = _post(reserved[i], user, text=f"Private synthetic Gaza and Ukraine evidence {i}.")
    rows["copy_target"] = _post(copy, 1, text=rows["evidence_0"]["text"])
    rows["copy_source"] = _post(20, 1, text=rows["evidence_0"]["text"], **_reply(rows["late"]))
    rows["copy_target_reply"] = _post(21, 0, **_reply(rows["copy_target"]))
    rows["evidence_reply"] = _post(22, 0, **_reply(rows["evidence_5"]))
    rows["dual"] = _post(dual, 0, text="Distinct synthetic Gaza and Ukraine.",
                         **_reply(rows["early"]), **_quote(rows["early"]))
    rows["reply"] = _post(reply, 0, langs=["deu"], **_reply(rows["early"]))
    rows["duplicate"] = rows["reply"].copy()
    rows["mismatch_repost"] = _repost(30, 0, rows["early"]) | {"text": "Gaza and Ukraine @@11"}
    rows["inherited"] = _repost(31, 1, rows["dual"])
    rows["repost_only"] = _post(32, 2, **_reply(rows["inherited"]))
    rows["wrong_author"] = _post(33, 0, reply_to=early, replied_author=3)
    rows["missing_id"] = _post(34, 0, replied_author=1)
    rows["missing_author"] = _post(35, 0, reply_to=early)
    rows["absent"] = _post(36, 0, reply_to=999, replied_author=1)
    rows["self"] = _post(37, 1, **_reply(rows["early"]))
    rows["collision_source1"] = _post(38, 0, **_reply(rows["early"]))
    rows["collision_source2"] = rows["collision_source1"].copy()
    rows["collision_source3"] = rows["collision_source1"] | {"text": "Different synthetic value"}
    rows["collision_target"] = _post(39, 2, **_reply(rows["collision_source1"]))
    rows["invalid_clock"] = _post(40, 0, date=202402302300, **_reply(rows["early"]))
    rows["outside_reply"] = _post(41, 0, **_reply(rows["outside"]))
    rows["late_reply"] = _post(42, 0, date=202403081200, **_reply(rows["late"]))
    rows["late_repost"] = _repost(43, 0, rows["late"])
    rows["late_quote"] = _post(44, 0, date=202403081200, **_quote(rows["late"]))
    rows["unlabelled_reply"] = _post(45, 0, date=202403081200, **_reply(rows["no_evidence"]))
    rows["unlabelled_repost"] = _repost(46, 0, rows["no_evidence"])
    rows["unlabelled_quote"] = _post(47, 0, date=202403081200, **_quote(rows["no_evidence"]))
    rows["empty_original"] = _post(50, 3, text="")
    rows["original_text_changed"] = _repost(51, 0, rows["empty_original"]) | {"text": "Synthetic carried text."}
    rows["null_original"] = _post(52, 3, text=None)
    rows["no_text_on_either"] = _repost(53, 0, rows["null_original"])
    return rows


def test_dictionary_overlap_boundaries_and_mismatch_classes():
    window = load_pass1()
    d = Settings.load(PROJECT_ROOT, window).dictionaries
    assert set(d.hits("#FreeGaza #IsraelHamasWar", "israel_palestine", "strict")) >= {
        "freegaza", "free gaza", "israel hamas war", "israelhamaswar"}
    assert "standwithukraine" in d.hits("＃StandWithUkraine", "russia_ukraine", "strict")
    assert "f 16" in d.hits("F–16", "russia_ukraine", "broad")
    assert not d.flags("megamariupol @@15 @123 @4567 Gazabyte")
    assert "west bank" not in d.hits("West @@12 Bank", "israel_palestine", "strict")
    assert d.flags("ceasefire") == sum(mask(topic, tier) for topic in ("israel_palestine", "russia_ukraine")
                                       for tier in ("broad", "superset"))
    assert d.flags("Gaza and Ukraine") & mask("israel_palestine", "strict")
    assert d.flags("Gaza and Ukraine") & mask("russia_ukraine", "strict")
    assert mismatch_kind("x  z", "x z") == "whitespace_only"
    assert mismatch_kind("x @@125", "x @abc.example") == "mention_replacement_compatible"
    assert mismatch_kind("x  @@125", "x @abc.example") == "mention_and_whitespace_compatible"
    assert mismatch_kind("x before", "x after") == "other_text_difference"
    assert spreadsheet_text(" \t=2+3") == "' \t=2+3"
    assert spreadsheet_text("Synthetic text.") == "Synthetic text."
    assert inclusion_probability(10, 2, 50, 10, 5) == pytest.approx(0.3)
    with duckdb.connect() as db:
        raw_views(db, {}, Settings.load(PROJECT_ROOT, window), window)
        assert db.execute("SELECT usable_clock(202302302100)").fetchone() == (False,)


@pytest.mark.slow
def test_prefix_end_to_end_with_diagnostics(project, tmp_path, monkeypatch):
    records = pass2_rows()
    paths = prepare(tmp_path / "data", records)
    run_pass1(paths, 4, project=project, trial_suffix="b", members_per_chunk=2, workers=1)
    with pytest.raises(ValueError, match=r"options\.members_per_chunk"):
        run_pass2(paths, 4, project=project, trial_suffix="b")
    options = dict(project=project, trial_suffix="b", members_per_chunk=2)
    reconcile(paths, 4, **options)
    source = pass1_directory(paths, 4, "b") / "pass1_manifest.json"
    manifest = read_json(source)
    for chunk in manifest["member_ranges"].values():
        action = chunk["files"]["actions"]
        file = source.parent / "actions" / action["name"]
        table = pq.read_table(file)
        pq.write_table(table.take(list(range(table.num_rows - 1, -1, -1))), file)
        action["bytes"] = file.stat().st_size
    write_json(source, manifest)
    report, manifest_path = run_pass2(paths, 4, **options)
    assert read_json(manifest_path) == report
    assert report["scope_note"] == "prefix only"
    assert report["post_id_cleanup"]["exact_duplicate_rows_removed"] == 1
    assert report["post_id_cleanup"]["exact_repeat_rows_including_collisions"] == 2
    assert report["post_id_cleanup"]["collision_rows_removed"] == 3
    cleanup = report["action_cleanup"]["reply"]
    assert cleanup["self_edges_flagged"] == cleanup["self_edges_removed_after_join"] == 1
    assert cleanup["collision_actions_removed_after_self_edges"] == 3
    assert cleanup["exact_duplicates_removed_after_self_edges"] == 1
    joins = report["target_resolution"]["reply"]["overall"]
    assert {key: joins[key] for key in ("author_mismatch", "id_absent", "repost_only", "missing_id", "collision")} == {
        "author_mismatch": 2, "id_absent": 1, "repost_only": 1, "missing_id": 1, "collision": 1}
    assert report["target_resolution"]["reply"]["within_window"]["resolved"] == joins["resolved"] - 1
    hashes = report["repost_text_check"]["overall"]
    assert hashes["match"] == 3 and hashes["mention_replacement_compatible"] == 1
    assert hashes["other_text_difference"] == 1 and hashes["both_hashes_unavailable"] == 1
    assert hashes["match_rate"] == 0.6
    assert report["dictionary_counts"]["overlap"]["strict"] > 0
    assert report["dictionary_counts"]["overlap"]["broad"] > report["dictionary_counts"]["overlap"]["strict"]
    assert report["evidence_split"] == {"reserved_post_ids": 9, "additional_exact_text_copy_ids": 2,
                                         "excluded_authored_post_ids": 11}
    destination = manifest_path.parent
    for topic in ("israel_palestine", "russia_ukraine"):
        interactions = pq.read_table(destination / f"interactions_{topic}.parquet").to_pylist()
        users = pq.read_table(destination / f"users_{topic}.parquet").to_pylist()
        assert {r["user"]: r["evidence_posts"] for r in users} == {0: 5, 1: 3, 2: 1, 3: 0}
        assert len(next(r for r in users if r["user"] == 0)["evidence_post_ids"]) == 5
        assert {r["source_post_id"] for r in interactions if r["late_target"]} == {42, 43, 44}
        assert sum(r["source_post_id"] == records["reply"]["post_id"] for r in interactions) == 1
        assert not ({20, 21, 22, 37, 38, 39, 40, 41} & {r["source_post_id"] for r in interactions})
        assert all(r["time_kind"] == ("source_post" if r["layer"] == "repost" else "action") for r in interactions)
        attrition = read_json(project / "results" / f"attrition_v0_{topic}.json")
        assert attrition["evidence_exclusions"]["reply"]["either"] == 3
        assert attrition["stages_7_to_9_by_k"]["3"]["common_cohort_events"]["reply"]["events"] == 2
        assert attrition["stages_7_to_9_by_k"]["3"]["unique_ordered_pairs"]["reply"]["events"] == 1
        assert "Prefix only" in (project / "docs" / f"attrition_v0_{topic}.md").read_text(encoding="utf-8")
        deciding = read_json(project / "results" / "deciding_number_v0.json")["topics"][topic]["by_k"]
        assert [deciding[str(k)]["proxy_labellable_accounts"] for k in (1, 3, 5)] == [3, 2, 1]
        assert deciding["3"]["both_endpoints"]["all_targets"] == {"reply_and_repost": 1, "all_three_layers": 1}
        assert deciding["3"]["actors_only"]["all_targets"] == {"reply_and_repost": 3, "all_three_layers": 3}
        assert deciding["5"]["both_endpoints"]["all_targets"] == {"reply_and_repost": 0, "all_three_layers": 0}
        assert deciding["5"]["actors_only"]["all_targets"] == {"reply_and_repost": 3, "all_three_layers": 3}
        assert deciding["5"]["actors_only"]["excluding_last_14_days"] == {"reply_and_repost": 2, "all_three_layers": 2}
        sheets = destination / "coding_sheets/DEMO_prefix"
        keys = destination / "coding_keys/DEMO_prefix"
        coding = read_csv(sheets / sheet_name(load_roster(project)["topicality"][CODERS[0]], "topicality", topic))
        key = read_csv(keys / f"topicality_{topic}_key.csv")
        assert set(coding[0]) == {"display_id", "text", "topical_yes_no"}
        assert [r["display_id"] for r in coding] == [r["display_id"] for r in key]
        assert all(r["topical_yes_no"] == "" for r in coding)
        assert len({r["post_id"] for r in key}) == len(key)
        assert all(float(r["inclusion_probability"]) == 1 for r in key)
        for layer in ("reply", "quote", "repost"):
            trace = read_csv(sheets / f"hand_trace_{topic}_{layer}.csv")
            assert any(r["sample"] == "random_retained" for r in trace)
            for row in trace:
                actor = json.loads(row["actor_row"])
                target = json.loads(row["target_row"])
                stages = json.loads(row["attrition_at_primary_k"])
                assert actor["post_id"] is not None and target["post_id"] is not None
                assert stages["topic_match"] and json.loads(row["dictionary_hits"])
        assert any(r["sample"] == "inherited_reply_retained" for r in read_csv(sheets / f"hand_trace_{topic}_repost.csv"))
    examples = read_csv(destination / "coding_sheets/DEMO_prefix/repost_text_mismatches.csv")
    assert {row["kind"] for row in examples} == {"mention_replacement_compatible", "other_text_difference"}
    assert not (paths.derived / "coding_sheets").exists()
    template = sheets / sheet_name(load_roster(project)["topicality"][CODERS[0]], "topicality", "israel_palestine")
    original = template.read_bytes()
    run_pass2(paths, 4, **options)
    assert original == template.read_bytes()
    assert not list((paths.derived / "tmp").iterdir())

    results = project / "results"
    write_json(results / "release_gap.json", {"scope": "full", "csv_reconciliation": {"csv_only": 0}})
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)
    assert cli.main(["cp1-brief", "--demo"]) == 0
    demo = (project / "checkpoints/cp1_brief_demo.md").read_text(encoding="utf-8")
    assert "DEMO — prefix only" in demo and "PENDING" not in demo
    assert "| Israel–Palestine | 1 / 1 | 3 / 3 |" in demo
    assert "| Russia–Ukraine | 1 / 1 | 3 / 3 |" in demo
    assert f"reply {joins['resolved_rate']:.2%}" in demo
    assert "Author mismatches = 2. Repost text hashes matched in 3 of 5 comparable pairs." in demo
    topics = read_json(results / "deciding_number_v0.json")["topics"]
    israel = topics["israel_palestine"]["by_k"]["3"]["common_cohort_accounts"]
    russia = topics["russia_ukraine"]["by_k"]["3"]["common_cohort_accounts"]
    assert f"(k = 3: {russia} vs {israel} common-cohort accounts)." in demo
    assert "If neither passes, follow-only becomes primary" in demo
    assert "about a third" not in demo
    assert "Private synthetic" not in demo and "@@42" not in demo

    manifest = read_json(source)
    manifest["member_ranges"]["chunk-000001.json"]["files"]["actions"]["bytes"] += 1
    write_json(source, manifest)
    with pytest.raises(ValueError, match="size differs"):
        run_pass2(paths, 4, **options)


@pytest.mark.slow
def test_full_destinations_and_sparse_trace_fallback_without_raw_access(project, tmp_path, monkeypatch):
    records = pass2_rows()
    for name in ("dual", "early", "late", "no_evidence", "cutoff_just_before"):
        records[name]["text"] = "Ordinary synthetic text."
    paths = prepare(tmp_path / "data", records)
    run_pass1(paths, project=project, workers=1)
    reconcile(paths, project=project)
    raw = paths.raw
    raw.rename(raw.with_name("offline"))

    def forbid_raw(function):
        def guarded(file, *args, **kwargs):
            if isinstance(file, (str, bytes, os.PathLike)):
                path = Path(os.path.abspath(os.fsdecode(file)))
                if path.is_relative_to(raw):
                    raise AssertionError("Pass 2 accessed the raw release")
            return function(file, *args, **kwargs)
        return guarded

    for module, name in ((builtins, "open"), (io, "open"), (os, "open"), (os, "stat")):
        monkeypatch.setattr(module, name, forbid_raw(getattr(module, name)))
    report, path = run_pass2(paths, project=project)
    assert path.parent == paths.derived / "pass2"
    assert report["scope"] == "full"
    sheets = paths.derived / "coding_sheets"
    assert not (sheets / "DEMO_prefix").exists()
    assert (paths.derived / "coding_keys" / "display_id_hmac.key").stat().st_size == 32
    trace = read_csv(sheets / "hand_trace_israel_palestine_repost.csv")
    assert len(trace) == 1 and trace[0]["sample"] == "inherited_reply_diagnostic"
    assert not json.loads(trace[0]["attrition_at_primary_k"])["topic_match"]

    results = project / "results"
    write_json(results / "release_gap.json", {"scope": "full", "csv_reconciliation": {"csv_only": 0}})
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)
    assert cli.main(["cp1-brief", "--results-dir", str(results)]) == 0
    brief = (project / "checkpoints/cp1_brief.md").read_text(encoding="utf-8")
    assert "PENDING" not in brief and "DEMO" not in brief
    assert "| Israel–Palestine | 0 / 0 | 0 / 0 |" in brief
    assert "| Valid targets |" in brief and "1/3 directed pairs or 4/6 events" in brief
    attrition = results / "attrition_v0_israel_palestine.json"
    report = read_json(attrition)
    write_json(attrition, report | {"pass1_reuse_key": "different-run"})
    assert cli.main(["cp1-brief"]) == 3
    assert "**PENDING**" in (project / "checkpoints/cp1_brief.md").read_text(encoding="utf-8")


def test_cp1_brief_marks_missing_full_results(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "PROJECT_ROOT", tmp_path)
    assert cli.main(["cp1-brief"]) == 3
    brief = (tmp_path / "checkpoints/cp1_brief.md").read_text(encoding="utf-8")
    assert "Pass 2 aggregates pending" in brief
    assert "**Join validity.** **PENDING**" in brief
    assert "| Israel–Palestine | **PENDING** | **PENDING** |" in brief
    assert "G1 passed. G2 pending." in brief
    assert "**Blinded coverage.** Common-cohort counts **PENDING**." in brief
