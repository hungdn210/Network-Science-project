import gzip

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from scripts import verify_follow_only
from wtad import analysis_freeze, cli, follow_only, proximity, rq3
from wtad.config import DataPaths
from wtad.core import run_core
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.rq1 import Interaction, LAYERS

IP, RU = analysis_freeze.G2_TOPICS
APPROVED = f"FROZEN 2026-12-10\nG2 FOLLOW_ONLY {IP} 2026-12-10\n## 13. Follow-only\nStatus: **APPROVED 2026-12-11**\n"


def _events():
    for post, author, time, replies, reposts, quotes in (
        (10, 100, 202401180000, [1, 1, 2, 17], [3], [1]),
        (11, 100, 202403182359, [2, 4], [3, 4], []),
        (12, 101, 202403190000, list(range(4, 16)), [16], [16]),
        (13, 101, 202401172359, [18], [19], []),
    ):
        for layer, actors in (("reply", replies), ("repost", reposts), ("quote", quotes)):
            for actor in actors:
                yield dict(actor=actor, target_author=author, target_post_id=post, layer=layer,
                           time=time if layer == "repost" else 202402010000,
                           time_kind="source_post" if layer == "repost" else "action")
    for i, layer in enumerate(LAYERS):
        for actor in (*range(1, 18), 100, 101):
            yield dict(actor=actor, target_author=999, target_post_id=1000 + 1000 * i + actor, layer=layer,
                       time=202402010000, time_kind="source_post" if layer == "repost" else "action")


@pytest.fixture
def prepared(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    paths = DataPaths(tmp_path / "private")
    (project / "config").mkdir(parents=True)
    (project / "config/pass2.toml").write_text("primary_threshold = 3\n", encoding="utf-8")
    (project / "analysis_plan.md").write_text(APPROVED, encoding="utf-8")
    paths.raw.mkdir(parents=True)
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        stream.writelines(f"{actor},990\n" for actor in (*range(1, 20), 100, 101, 999))
        stream.write("1,100\n4,100\n100,4\n101,16\n")
    pass2 = paths.derived / "pass2"
    pass2.mkdir(parents=True)
    interfaces = {}
    for topic in (IP, RU):
        events, users = pass2 / f"interactions_{topic}.parquet", pass2 / f"users_{topic}.parquet"
        pq.write_table(pa.Table.from_pylist(list(_events())), events)
        pq.write_table(pa.table({"user": [100, 101], "evidence_posts": [3, 3]}), users)
        interfaces.update({p.name: p.stat().st_size for p in (events, users)})
    manifest = pass2 / "pass2_manifest.json"
    write_json(manifest, {"scope": "full", "source_directory": "pass1", "primary_k": 3,
                          "pass1_reuse_key": "fixture", "private_output_bytes": {"interfaces": interfaces}})
    monkeypatch.setenv("WTAD_DATA_ROOT", str(paths.root))
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)
    monkeypatch.setattr(proximity, "MIN_BIN_PAIRS", 3)
    assert cli.main(["follow-index"]) == 0
    for topic in (IP, RU):
        assert cli.main(["proximity", "--topic", topic]) == 0
        pairs = paths.derived / "follow" / topic / "pairs.parquet"
        table = pq.read_table(pairs)
        planted = {(1, 100): .95, (2, 100): .85, (3, 100): .1, (4, 100): .5, (17, 100): None,
                   (4, 101): .21, (16, 101): .9, **{(actor, 101): .09 for actor in range(5, 16)}}
        rows = table.to_pylist()
        for row in rows:
            pair = (row["actor"], row["target_author"])
            if pair in planted:
                value = planted[pair]
                row["overlap_percentile"] = value
                for field in (proximity.PRIMARY, *follow_only.ROBUSTNESS_STRATA):
                    row[field] = None if value is None else ("far" if value <= .5 else "near")
            if pair == (16, 101):
                row["trimmed_overlap_median"] = None
        pq.write_table(pa.Table.from_pylist(rows, schema=table.schema), pairs)
        receipt_path = pairs.with_name("feasibility.json")
        receipt = read_json(receipt_path)
        write_json(receipt_path, receipt | {"pairs_sha256": file_sha256(pairs)})
    capsys.readouterr()
    return project, paths


def _output(project, topic=IP):
    return project / "results" / f"follow_only_{topic}.json"


def test_equal_posts_tier_b_distinct_reactors_and_robustness(prepared):
    project, _ = prepared
    assert cli.main(["follow-only", "--topic", IP]) == 0
    result = read_json(_output(project))
    assert result["role"] == "primary"
    rq1 = result["rq1"]
    # Equal posts: ((.95+.85)/2-.1 + (.85+.5)/2-(.5+.1)/2 + (.21+11*.09)/12-.9)/3 = .375/3.
    # Pooling reactors: (1.8+1.35+1.2)/16 - (.1+.6+.9)/4 = -.128125.
    assert (1.8 + 1.35 + 1.2) / 16 - (.1 + .6 + .9) / 4 == pytest.approx(-.128125)
    assert rq1["primary"]["estimate"] == pytest.approx(100 * .375 / 3)
    assert rq1["primary"]["layer_means"] == pytest.approx({"reply": 100 * (0.9 + 0.675 + 0.1) / 3,
                                                           "repost": 100 * (0.1 + 0.3 + 0.9) / 3})
    assert (rq1["primary"]["posts"], rq1["primary"]["authors"]) == (3, 2)
    assert rq1["tier_b"]["estimate"] == pytest.approx(75)
    assert (rq1["tier_b"]["posts"], rq1["tier_b"]["authors"]) == (2, 1)
    assert rq1["tier_a_on_tier_b_posts"]["estimate"] == pytest.approx(58.75)
    assert rq1["tier_a_on_tier_b_posts"]["posts"] == 2
    assert rq1["direct_links"]["reply"] == {"scored_units": 16, "units": "percent", "reactor_follows_author": 12.5,
                                           "author_follows_reactor": 6.25, "either": 12.5}
    assert rq1["direct_links"]["repost"] == {"scored_units": 4, "units": "percent", "reactor_follows_author": 25,
                                            "author_follows_reactor": 50, "either": 50}
    assert rq1["secondary"]["quote_minus_repost"]["estimate"] == pytest.approx(42.5)
    assert rq1["secondary"]["reply_minus_quote"]["estimate"] == pytest.approx(-42.5)
    assert rq1["secondary"]["far_share_difference"]["estimate"] == pytest.approx(-100 / 6)
    variants = rq1["robustness"]
    assert variants["all_retained"]["posts"] == 4
    assert variants["snapshot_window"]["posts"] == 2
    assert variants["snapshot_window"]["estimate"] == pytest.approx(58.75)
    # Reactor 4 used both layers on post 11, but its reply on post 12 remains.
    assert variants["exclusive_reactors"]["posts"] == 3
    assert variants["exclusive_reactors"]["estimate"] == pytest.approx(100 * (.8 + .75 - .8) / 3)
    trimmed = variants["alternative_far_shares"]["trimmed_overlap_median"]
    assert trimmed["far_share_difference"]["posts"] == trimmed["primary_far_share_on_same_posts"]["posts"] == 2
    assert trimmed["primary_far_share_on_same_posts"]["estimate"] == pytest.approx(-75)
    assert result["low_overlap_bridges"] == result["rq2"]["low_overlap_bridges"]


def test_bootstrap_blocks_and_streams(prepared, monkeypatch):
    project, _ = prepared
    run_core(IP, project=project, require_g2=True)
    result = read_json(_output(project))["rq1"]
    # The two possible single-author resamples average (.8+.375)/2 and -.8 respectively.
    assert result["primary"]["author_bootstrap_pp"]["interval95"] == pytest.approx([-80, 58.75])
    assert result["primary"]["author_bootstrap_pp"]["defined_draws"] == 999
    assert result["tier_b"]["author_bootstrap_pp"]["interval95"] is None
    assert result["tier_b"]["author_bootstrap_pp"]["draws"] == 999
    assert result["primary"]["leave_one_target_author_out"] == pytest.approx({
        "max_absolute_change_pp": 100 * (.8 + .375 / 3), "posts_removed": 2,
    })
    follow_only.run_follow_only(IP, project=project)
    assert read_json(_output(project))["rq1"] == result
    monkeypatch.setattr(follow_only, "ROBUSTNESS_STRATA", ("trimmed_overlap_median",))
    follow_only.run_follow_only(IP, project=project)
    assert read_json(_output(project))["rq1"]["primary"] == result["primary"]


def test_amendment_guard():
    analysis_freeze.require_follow_amendment(APPROVED)
    with pytest.raises(RuntimeError, match="APPROVED"):
        analysis_freeze.require_follow_amendment(APPROVED.replace("APPROVED 2026-12-11", "PROPOSED"))
    for contents, match in (
        (APPROVED.replace("FROZEN", "PROPOSED"), "FROZEN"),
        (APPROVED + f"G2 FOLLOW_ONLY {RU} 2026-12-10\n", "G2 FOLLOW_ONLY"),
        (APPROVED.replace("2026-12-10\n##", "2026-02-30\n##"), "G2 FOLLOW_ONLY"),
        (APPROVED.replace(f"G2 FOLLOW_ONLY {IP}", "G2 PRIMARY israel_palestine"), "G2 FOLLOW_ONLY"),
        (APPROVED.replace("APPROVED 2026-12-11", "APPROVED 2026-02-30"), "APPROVED"),
        (APPROVED.replace("## 13. Follow-only", "## 13. Follow-only\n## 14. Other"), "APPROVED"),
    ):
        with pytest.raises(RuntimeError, match=match):
            analysis_freeze.require_follow_amendment(contents)


@pytest.mark.parametrize(("cohort", "metric", "message"), [
    ("retained_common_cohort", "posts", "Primary posts"),
    ("retained_common_cohort", "authors", "Primary authors"),
    ("all_retained", "posts", "All-retained posts"),
])
def test_published_support_stops_run(prepared, cohort, metric, message, monkeypatch):
    project, _ = prepared
    path = project / "results" / f"proximity_feasibility_{IP}.json"
    receipt = read_json(path)
    receipt[cohort]["same_post"]["reply+repost"]["matched_scorable"][metric] += 1
    write_json(path, receipt)
    monkeypatch.setattr(follow_only, "_estimate", lambda *args, **kw: pytest.fail("Support must precede estimation"))
    with pytest.raises(RuntimeError, match=message):
        run_core(IP, project=project, require_g2=True)
    assert not _output(project).exists()


def test_conflicting_repost_times_stop_run(prepared):
    project, paths = prepared
    pass2 = paths.derived / "pass2"
    events = pass2 / f"interactions_{IP}.parquet"
    table = pq.read_table(events)
    duplicate = next(row for row in table.to_pylist() if row["layer"] == "repost" and row["target_post_id"] == 10)
    duplicate["time"] += 1
    pq.write_table(pa.concat_tables([table, pa.Table.from_pylist([duplicate], schema=table.schema)]), events)
    manifest = pass2 / "pass2_manifest.json"
    receipt = read_json(manifest)
    receipt["private_output_bytes"]["interfaces"][events.name] = events.stat().st_size
    write_json(manifest, receipt)
    scores = paths.derived / "follow" / IP / "feasibility.json"
    write_json(scores, read_json(scores) | {"pass2_manifest_sha256": file_sha256(manifest)})
    with pytest.raises(RuntimeError, match="Conflicting publication times"):
        follow_only.run_follow_only(IP, project=project)
    assert not _output(project).exists()


def test_fold_disjointness_and_concentration(monkeypatch):
    edges = {"reply": [Interaction(1, 2, "reply", 10), Interaction(1, 2, "reply", 11), Interaction(1, 3, "reply", 12)],
             "repost": [Interaction(1, 2, "repost", 10)], "quote": [Interaction(2, 3, "quote", 12)]}
    cohort, far = {1, 2, 3, 4}, {(1, 2), (1, 3), (2, 3)}
    bridges = rq3.follow_bridges(edges, cohort, far, random_draws=2)
    assert sum(order["original_low_overlap_links"] for order in bridges["fold_orders"]) == 4
    concentration = follow_only._low_overlap_concentration(edges, cohort, far)
    assert concentration["links"] == 4
    # Descending counts: [3,1,0,0], [2,2,0,0], and [3,3,2,0].
    for role, gini, top in (("senders", 10 / 16, 3 / 4), ("recipients", 8 / 16, 2 / 4),
                            ("both_roles", 10 / 32, 3 / 8)):
        assert concentration[role] == {"accounts": 4, "gini": gini, "top_share": [top, top]}
    leaking = (rq3.Fold(1, rq3.SEED, (edges["reply"][0],)),
               rq3.Fold(2, rq3.SEED, (Interaction(2, 1, "quote", 20),)))
    monkeypatch.setattr(rq3, "split_folds", lambda *args: leaking)
    with pytest.raises(RuntimeError, match="both follow-only folds"):
        rq3.follow_bridges(edges, cohort, far)


def test_replication_and_independent_verification(prepared, capsys):
    project, _ = prepared
    assert cli.main(["follow-only", "--topic", RU]) == 0
    path = _output(project, RU)
    result = read_json(path)
    assert result["role"] == "replication"
    assert verify_follow_only.main(["--topic", RU], project=project) == 0
    assert "primary percentile points" in capsys.readouterr().out
    result["rq1"]["tier_b"]["estimate"] += 1e-8
    write_json(path, result)
    assert verify_follow_only.main(["--topic", RU], project=project) == 1
    captured = capsys.readouterr()
    assert "tier_b percentile points" in captured.out
    assert "differs for tier_b" in captured.err
    result["rq1"]["tier_b"]["estimate"] -= 1e-8
    result["rq1"]["robustness"]["snapshot_window"]["posts"] += 1
    write_json(path, result)
    assert verify_follow_only.main(["--topic", RU], project=project) == 1
    assert "differs for robustness.snapshot_window" in capsys.readouterr().err
