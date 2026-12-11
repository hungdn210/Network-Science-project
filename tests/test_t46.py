from contextlib import closing
from dataclasses import replace
import gzip
from hashlib import blake2b
import json

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tests.test_t23 import fixture as follow_fixture
from tests.test_t33 import APPROVED
from tests.test_t45 import (END, IP, START, delete, did, dictionaries, post, quote_embed, reply, repost,
                            run_stream, save_list, uri)
from wtad import cli, follow_null, follow_null_exploratory as exploratory, proximity
from wtad.live import analysis, randomization, sample, support
from wtad.pass1_state import read_json, write_json


@pytest.fixture
def archive(tmp_path, monkeypatch):
    project, paths = follow_fixture(tmp_path, monkeypatch)
    (project / "analysis_plan.md").write_text(APPROVED, encoding="utf-8")
    base = 900_001
    following = [(10, 11), (10, 11), (10, 12), (13, 14), (10, 11), (13, 15), (), (10, 11)]
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        for actor, targets in enumerate(following):
            stream.writelines(f"{base + actor},{base + target}\n" for target in targets)
    events = {
        "reply": [(1, 0, 20), (1, 0, 20), (2, 0, 20), (3, 0, 21), (2, 1, 23), (5, 6, 24)],
        "repost": [(3, 0, 20), (1, 0, 21), (2, 0, 21), (1, 0, 22), (0, 1, 23)],
        "quote": [(2, 0, 20), (4, 0, 20), (3, 0, 22), (0, 1, 23)],
    }
    pass2 = paths.derived / "pass2"
    interactions = pass2 / f"interactions_{IP}.parquet"
    pq.write_table(pa.Table.from_pylist([
        {"actor": base + actor, "target_author": base + author, "target_post_id": base + target,
         "layer": layer, "time": 202402010000, "time_kind": "source_post" if layer == "repost" else "action"}
        for layer, edges in events.items() for actor, author, target in edges
    ]), interactions)
    manifest = pass2 / "pass2_manifest.json"
    record = read_json(manifest)
    record["private_output_bytes"]["interfaces"][interactions.name] = interactions.stat().st_size
    write_json(manifest, record)
    for command in (["follow-index"], ["proximity", "--topic", IP], ["follow-only", "--topic", IP]):
        assert cli.main(command) == 0
    monkeypatch.setattr(follow_null, "PRIMARY_SUPPORT", (3, 2))
    monkeypatch.setattr(follow_null, "_DEFAULT_SCHEDULE", replace(follow_null._DEFAULT_SCHEDULE, draws=4))
    return project, base


def test_archive_all_and_default_output(archive, monkeypatch, capsys):
    project, base = archive
    follow_null.run_follow_null(IP, project=project)
    monkeypatch.setattr(exploratory, "generation_record", lambda *args, **kwargs: kwargs | {"command": args[1]})
    command = ["follow-null-exploratory", "--topic", IP]
    cohort_file = project / "results" / f"follow_null_exploratory_{IP}.json"
    all_file = project / "results" / f"follow_null_exploratory_all_{IP}.json"
    published_file = project / "results" / f"follow_only_{IP}.json"

    assert cli.main(command) == 0
    cohort_bytes = cohort_file.read_bytes()
    cohort = json.loads(cohort_bytes)
    assert set(cohort["contrasts"]) == {"tier_a", "tier_b", "quote_minus_repost", "reply_minus_quote"}
    assert "population" not in cohort
    assert cohort["contrasts"]["quote_minus_repost"]["observed_gap"] == pytest.approx(-40 / 3)
    assert cli.main([*command, "--population", "cohort"]) == 0
    assert cohort_file.read_bytes() == cohort_bytes

    assert cli.main([*command, "--population", "all"]) == 0
    assert cohort_file.read_bytes() == cohort_bytes
    raw = all_file.read_text(encoding="utf-8")
    assert all(str(base + i) not in raw for i in range(25))
    assert not {"actor", "target_author", "post_id", "account_id", "text"}.intersection(raw.split('"'))
    result = json.loads(raw)
    assert result["status"] == "exploratory" and result["population"] == "all retained accounts"
    assert (result["rows"], result["edges"]) == (6, 12)
    assert result["reference_pairs"] == 6 and result["pairs_excluded_in_observed_network"] == 1
    assert result["enumeration"]["passed"]
    published = read_json(published_file)
    # Six scored directed pairs have one zero, two ones, and three twos as overlap counts.
    # Their midranks are 1/12, 1/3 and 3/4. Each contrast uses a different set of posts.
    expected = {
        "quote_minus_repost": (-5 / 72, 3, ".quote_minus_repost"),
        "reply_minus_repost": (-5 / 36, 3, ""),
        "reply_minus_quote": (-5 / 24, 2, ".reply_minus_quote"),
    }
    assert result["contrasts"].keys() == expected.keys()
    for name, (gap, posts, suffix) in expected.items():
        contrast = result["contrasts"][name]
        estimate = contrast["primary_reference"]
        assert (contrast["posts"], contrast["authors"]) == (posts, 2)
        assert estimate["estimate"] == pytest.approx(100 * gap)
        assert estimate["bootstrap_stream_name"] == f"{IP}.robustness.all_retained{suffix}"
        assert contrast["observed_gap"] == pytest.approx(100 * gap)
        assert contrast["tail_probability"] is None
    reference = published["rq1"]["robustness"]["all_retained"]
    assert result["contrasts"]["reply_minus_repost"]["primary_reference"] == reference
    assert reference["author_bootstrap_pp"]["interval95"] == pytest.approx([-500 / 12, 0])
    assert len(result["chains"]) == 4
    for chain in result["chains"]:
        assert len(chain["draws"]) == 4
        for draw in chain["draws"]:
            assert draw["checks"] == dict.fromkeys(exploratory.CHECKS, True)
            assert draw["gaps"].keys() == expected.keys()

    reference["author_bootstrap_pp"]["interval95"][0] -= 1
    write_json(published_file, published)
    monkeypatch.setattr(exploratory, "_run_chains", lambda *args: pytest.fail("Sampled after a failed estimate check"))
    with pytest.raises(SystemExit, match="1"):
        cli.main([*command, "--population", "all"])
    assert "differs from the published all-retained follow-only result" in capsys.readouterr().err
    assert all_file.read_text(encoding="utf-8") == raw


def quote(actor, key, target):
    return post(actor, key, START + 1, "", (), embed=quote_embed(target))


@pytest.fixture
def live(tmp_path, dictionaries, monkeypatch):
    private, project = tmp_path / "data", tmp_path / "project"
    path = private / "live_2026/sample.sqlite"
    monkeypatch.setenv("WTAD_DATA_ROOT", str(private))
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)
    monkeypatch.setattr(support, "now_us", lambda: END)
    monkeypatch.setattr(proximity, "MIN_BIN_PAIRS", 3)
    first, second, third = uri("b", "first"), uri("c", "second"), uri("c", "third")
    single, extra, cap = uri("a", "single"), uri("b", "extra"), uri("f", "cap")
    def rank(actor):
        return blake2b(f"{sample.SEED}:{cap}:repost:{did(actor)}".encode()).digest()

    fillers = [f"filler-{i}" for i in range(100) if rank(f"filler-{i}") < rank("d")][:10]
    assert len(fillers) == 10
    events = [post(author, key, START) for author, key in (
        ("b", "first"), ("c", "second"), ("c", "third"), ("a", "single"), ("b", "extra"), ("f", "cap"))]
    events += [reply(actor, key, START + 1, target) for actor, key, target in (
        ("a", "r1", first), ("d", "r1", first), ("e", "r1", first), ("x", "r1", first),
        ("e", "r2", second), ("b", "r3", third), ("g", "r1", cap))]
    events += [repost(actor, key, START + 1, target) for actor, key, target in (
        ("c", "s1", first), ("a", "s2", second), ("e", "s2", second), ("x", "s0", extra),
        *((actor, "s4", cap) for actor in ["d", *fillers]))]
    events += [quote(actor, key, target) for actor, key, target in (
        ("c", "q1", first), ("b", "q2", second), ("d", "q3", third), ("b", "q0", single),
        ("e", "q0", extra), ("x", "deleted-quote", single))]
    events.append(delete("x", "deleted-quote", START + 2))
    with closing(sample.connect(path, create=True)) as db:
        run_stream(db, dictionaries, [*events, {"time_us": END, "kind": "account"}])
        following = {"a": ["l", "m"], "b": ["l", "m"], "c": ["l", "n"], "d": ["o", "p"], "x": ["o", "p"]}
        for actor in ("a", "b", "c", "d", "e", "x", "f", "g", *fillers):
            save_list(db, actor, following.get(actor, []))
        db.execute("INSERT INTO metadata VALUES ('synthetic', '1')")
        db.commit()
    return path


def test_live_cohort_and_shared_draws(live, tmp_path):
    with closing(sample.connect(live)) as db:
        posts, cohort = sample.posts_and_cohort(db, IP, END)
        assert cohort == {did(actor) for actor in "abcde"}
        assert uri("a", "single") not in posts and set(posts[uri("c", "second")][1]["repost"]) == {did("a"), did("e")}
        assert did("d") not in posts[uri("f", "cap")][1]["repost"]
        assert not sample.posts_and_cohort(db, IP, START + sample.REACTION_AGE - 1)[1]
        db.execute("UPDATE reactions SET deleted=0 WHERE rkey='deleted-quote'")
        assert sample.posts_and_cohort(db, IP, END)[1] == cohort | {did("x")}
        db.rollback()
        result, network, users, scores, matched = analysis._prepare(db, IP, END, tmp_path, pilot=True, incomplete=False)

    # Whole-sample midranks are 3/14, 9/14 and 13/14 for overlaps of zero, one and two.
    assert sorted(scores.values()) == [3 / 14] * 3 + [9 / 14] * 3 + [13 / 14]
    expected = {"cohort_quote_minus_repost": (0, 2, 2), "cohort_reply_minus_repost": (-1 / 14, 1, 1),
                "cohort_reply_minus_quote": (5 / 28, 2, 2)}
    extended = randomization.run(network, users, scores, matched, tmp_path, pilot=True)
    for name, (gap, posts, authors) in expected.items():
        estimate = result["estimates"][name]
        assert estimate["estimate"] == pytest.approx(100 * gap)
        assert (estimate["posts"], estimate["authors"]) == (posts, authors)
        assert estimate["bootstrap_stream_name"] == f"live.{IP}.{name}"
        assert extended["contrasts"][name]["observed_gap"] == pytest.approx(100 * gap)
    original = randomization.run(network, users, scores, {name: matched[name] for name in sample.CONTRASTS},
                                 tmp_path, pilot=True)
    for old_chain, new_chain in zip(original["chains"], extended["chains"], strict=True):
        for old, new in zip(old_chain["draws"], new_chain["draws"], strict=True):
            assert old == new | {"gaps": {name: new["gaps"][name] for name in sample.CONTRASTS}}


@pytest.mark.parametrize(("gap", "author_upper", "observed", "posts", "authors", "expected"), [
    (-2, -1, -2, 200, 100, "Repeated"),
    (-2, 0, -2, 200, 100, "Partly repeated"),
    (-2, -1, -1, 200, 100, "Partly repeated"),
    (-2, 0, -1, 200, 100, "Not repeated"),
    (0, -1, -1, 200, 100, "Not repeated"),
    (-2, -1, -2, 199, 100, "Too few posts"),
    (-2, -1, -2, 200, 99, "Too few posts"),
])
def test_live_decision(gap, author_upper, observed, posts, authors, expected):
    estimate = {"estimate": gap, "author_bootstrap_pp": {"interval95": [-4, author_upper]},
                "posts": posts, "authors": authors}
    null = {"observed_gap": observed, "null_interval_95": [-1, 1]}
    names = ("quote_minus_repost", "cohort_quote_minus_repost")
    decisions = analysis._decisions(dict.fromkeys(names, estimate), dict.fromkeys(names, null))
    assert decisions == {"all_accounts": "Repeated" if expected == "Too few posts" else expected,
                         "cohort": expected}


def test_live_support_cohort_counts_and_privacy(live, capsys, monkeypatch):
    monkeypatch.setattr(proximity, "score_pairs", lambda *args: pytest.fail("Scored during support"))
    assert cli.main(["live-support", "--topic", IP]) == 0
    raw = capsys.readouterr().out
    result = json.loads(raw)
    assert result == read_json(live.parent / f"support_{IP}.json")
    assert result["cohort_accounts"] == 5
    assert result["cohort_layer_combinations"] == {
        "quote+repost": {"before_follow_lists": {"posts": 2, "authors": 2},
                         "with_nonempty_lists": {"posts": 2, "authors": 2}},
        "reply+repost": {"before_follow_lists": {"posts": 2, "authors": 2},
                         "with_nonempty_lists": {"posts": 1, "authors": 1}},
        "reply+quote": {"before_follow_lists": {"posts": 3, "authors": 2},
                        "with_nonempty_lists": {"posts": 2, "authors": 2}},
    }
    assert all(word not in raw.replace('"stream_gaps"', '') for word in ('score', 'gap', 'did:', 'at://'))
