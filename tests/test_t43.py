from dataclasses import replace
import gzip
from itertools import permutations
from shutil import copyfile

import networkx as nx
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tests.test_t23 import fixture as follow_fixture
from tests.test_t33 import APPROVED, IP, RU
from wtad import cli, follow_communities as communities, results_manifest
from wtad.config import DataPaths, PROJECT_ROOT
from wtad.null_config import load_nulls
from wtad.nulls import DirectedGraph, sample_pair_null
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.rq1 import LAYERS

ARCHIVE = tuple(range(901001, 901008))
BUNDLE = tuple(range(620001, 620008))
MAIN = ("A", "A", "A", "B", "B", "B", "C")
FOLLOW = [(0, 1), (1, 0), (1, 2), (3, 4), (4, 5)]


def _write_partition(path, labels, *, reverse=False):
    rows = list(zip(BUNDLE, labels, strict=True))
    path.write_text("account,community\n" + "".join(f"{n},{label}\n" for n, label in rows[::(-1 if reverse else 1)]),
                    encoding="utf-8")


def _write_runs(path, labels=MAIN, count=10):
    headers = [f"arbitrary {BUNDLE[0] + i}" for i in range(count)]
    rows = [",".join([str(number), "same", *[f"group {label}"] * (count - 1)])
            for number, label in zip(BUNDLE, labels, strict=True)]
    path.write_text("\n".join([",".join(["account", *headers]), *rows]) + "\n", encoding="utf-8")


@pytest.fixture
def handoff(tmp_path, monkeypatch, capsys):
    project, paths = follow_fixture(tmp_path, monkeypatch)
    (project / "analysis_plan.md").write_text(APPROVED, encoding="utf-8")
    for name in ("nulls.toml", "project.toml"):
        copyfile(PROJECT_ROOT / "config" / name, project / "config" / name)
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        for tail, head in FOLLOW:
            stream.write(f"{ARCHIVE[tail]},{ARCHIVE[head]}\n")
        for account in ARCHIVE:
            stream.write(f"{account},1000001\n")
    rows = []
    for post, author, *reactions in (
        (800001, 0, [1, 1, 3, 6], [2], [3]),
        (800002, 0, [3], [4], []),
        (800003, 3, [4], [1, 2], [5, 0]),
    ):
        for layer, actors in zip(("reply", "repost", "quote"), reactions, strict=True):
            rows.extend((actor, author, post, layer) for actor in actors)
    rows.extend((actor, (actor + 1) % 7, 800010 + i * 10 + actor, layer)
                for i, layer in enumerate(LAYERS) for actor in range(7))
    pass2 = paths.derived / "pass2"
    interactions = pass2 / f"interactions_{IP}.parquet"
    pq.write_table(pa.Table.from_pylist([
        dict(actor=ARCHIVE[a], target_author=ARCHIVE[b], target_post_id=post, layer=layer,
             time=202402010000, time_kind="source_post" if layer == "repost" else "action")
        for a, b, post, layer in rows
    ]), interactions)
    manifest = pass2 / "pass2_manifest.json"
    receipt = read_json(manifest)
    receipt["private_output_bytes"]["interfaces"][interactions.name] = interactions.stat().st_size
    write_json(manifest, receipt)
    assert cli.main(["follow-index"]) == 0
    assert cli.main(["proximity", "--topic", IP]) == 0
    pairs = paths.derived / "follow" / IP / "pairs.parquet"
    table = pq.read_table(pairs)
    records = table.to_pylist()
    for row in records:
        row["overlap_percentile"] = None if (row["actor"], row["target_author"]) == (ARCHIVE[6], ARCHIVE[0]) else .5
    pq.write_table(pa.Table.from_pylist(records, schema=table.schema), pairs)
    feasibility = pairs.with_name("feasibility.json")
    receipt = read_json(feasibility)
    receipt["pairs_sha256"] = file_sha256(pairs)
    write_json(feasibility, receipt)
    assert cli.main(["follow-only", "--topic", IP]) == 0
    capsys.readouterr()

    key_dir = paths.derived / "stance_keys" / communities.BUNDLE
    key_dir.mkdir(parents=True)
    for topic, accounts, numbers in ((IP, ARCHIVE, BUNDLE), (RU, ARCHIVE[:6], BUNDLE[:6])):
        (key_dir / f"accounts_{topic}.csv").write_text(
            "account,number\n" + "".join(f"{a},{n}\n" for a, n in zip(accounts, numbers, strict=True)), encoding="utf-8")
    follows = paths.derived / "outbox" / communities.BUNDLE / "claudio"
    follows.mkdir(parents=True)
    (follows / f"follows_{IP}.csv").write_text(
        "follower,followee\n" + "".join(f"{BUNDLE[a]},{BUNDLE[b]}\n" for a, b in FOLLOW), encoding="utf-8")
    main, runs = tmp_path / f"{BUNDLE[0]}.csv", tmp_path / f"{ARCHIVE[0]}.csv"
    _write_partition(main, MAIN)
    _write_runs(runs)
    settings = load_nulls(project)
    monkeypatch.setattr(communities, "load_nulls", lambda root: replace(
        settings, pair=replace(settings.pair, samples_per_chain=8)))
    monkeypatch.setattr(communities, "MAX_DRAWS_PER_CHAIN", 16)
    monkeypatch.setattr(results_manifest, "utc_now", lambda: "fixture time")
    return project, main, runs


def _cli(handoff, *args):
    return cli.main(["follow-communities", "--topic", IP, "--communities", str(handoff[1]), *map(str, args)])


def _assert_private(text):
    assert all(str(value) not in text for value in (*ARCHIVE, *BUNDLE, 800001, 800002, 800003))


def test_cli_aggregates_modularity_support_and_provenance(handoff, capsys):
    project, main, runs = handoff
    assert _cli(handoff, "--runs", runs) == 0
    path = project / "results" / f"follow_communities_{IP}.json"
    _assert_private(path.read_text())
    _assert_private(capsys.readouterr().out)
    result = read_json(path)
    assert result["status"] == "secondary"
    summary = result["partition"]
    follow = nx.Graph(FOLLOW)
    follow.add_node(6)
    assert summary["modularity"] == nx.community.modularity(follow, [{0, 1, 2}, {3, 4, 5}, {6}]) == .5
    assert (summary["accounts"], summary["follow_links"], summary["communities"], summary["isolates"]) == (7, 4, 3, 1)
    assert summary["single_account_communities"] == 1
    assert summary["community_sizes_at_least_10"] == []
    assert summary["accounts_in_smaller_communities"] == 7
    assert summary["highest_modularity_run"] == 2
    assert summary["run_modularities"] == [{"run": i, "modularity": .5 if i > 1 else 0} for i in range(1, 11)]
    assert all(summary[key] for key in ("main_matches_run", "main_has_highest_modularity", "selection_verified"))
    # 36 equal-partition comparisons and 9 against the single-community run.
    assert summary["adjusted_rand_index"] == pytest.approx({"mean": .8, "min": 0, "max": 1})
    assert {layer: (block["distinct_pairs"], block["crossing_share"]) for layer, block in result["pairs"].items()} == {
        "reply": (10, .4), "repost": (10, .5), "quote": (10, .5),
    }
    reply, quote = (result["same_post"][name] for name in communities.CONTRASTS)
    assert (reply["posts"], reply["authors"], quote["posts"], quote["authors"]) == (3, 2, 2, 2)
    assert reply["estimate"] == pytest.approx(-100 / 6)
    assert reply["layer_means"] == pytest.approx({"reply": 50, "repost": 200 / 3})
    assert reply["author_bootstrap_pp"]["interval95"] == [-100, 25]
    assert reply["author_bootstrap_pp"]["draws"] == 999
    assert reply["bootstrap_stream_name"] == f"{IP}.communities.reply_minus_repost"
    assert quote["estimate"] == 25
    assert quote["author_bootstrap_pp"]["interval95"] == [-50, 100]
    assert quote["status"] == result["by_run"]["status"] == "exploratory"
    assert result["by_run"]["runs"][0] == {"run": 1, "pairs": dict.fromkeys(LAYERS, 0),
                                           "same_post": dict.fromkeys(communities.CONTRASTS, 0)}
    assert result["by_run"]["runs"][1]["same_post"] == pytest.approx(
        {"reply_minus_repost": -100 / 6, "quote_minus_repost": 25})
    assert result["by_run"]["runs"][1]["same_post"] == {
        name: contrast["estimate"] for name, contrast in result["same_post"].items()
    }
    assert result["limit"] == communities.LIMIT
    generation = result["generation"]
    assert generation["plan_sha256"] == file_sha256(project / "analysis_plan.md")
    assert generation["communities_sha256"] == file_sha256(main)
    assert generation["runs_sha256"] == file_sha256(runs)
    entries = results_manifest.write_manifest(project)
    entry = entries[f"results/{path.name}"]
    assert entry["provenance_sources"] == "producer"
    assert entry["generating_command"] == generation["generating_command"]
    assert "warning" not in capsys.readouterr().err.lower()

    _write_partition(main, ["new " + label.lower() for label in MAIN], reverse=True)
    assert _cli(handoff, "--runs", runs) == 0
    relabelled = read_json(path)
    assert relabelled["generation"]["communities_sha256"] != generation["communities_sha256"]
    relabelled["generation"]["communities_sha256"] = generation["communities_sha256"]
    assert relabelled == result


@pytest.mark.parametrize(("labels", "expected"), [(("group",) * 7, 0), (tuple(range(7)), 1)])
def test_extreme_partitions_without_runs(handoff, tmp_path, labels, expected):
    _, main, _ = handoff
    trial = tmp_path / "private-trial"
    _write_partition(main, labels)
    assert _cli(handoff, "--output-dir", trial) == 0
    filename = f"follow_communities_{IP}.json"
    assert not (handoff[0] / "results" / filename).exists()
    result = read_json(trial / filename)
    assert result["partition"]["selection_verified"] is False
    assert "by_run" not in result
    for layer in result["pairs"].values():
        assert layer["crossing_share"] == expected
        assert layer["null"]["trials"][-1]["null_mean"] == expected
    for contrast in result["same_post"].values():
        assert contrast["estimate"] == 0
        assert set(contrast["layer_means"].values()) == {100 * expected}


@pytest.mark.parametrize(("labels", "message", "modularity"), [
    (("same",) * 7, "ranks below", "0"),
    ((*MAIN[:6], "B"), "matches no run", "0.5"),
])
def test_selection_violations_stop_publish(handoff, capsys, labels, message, modularity):
    project, main, runs = handoff
    _write_partition(main, labels)
    with pytest.raises(SystemExit, match="1"):
        _cli(handoff, "--runs", runs)
    error = capsys.readouterr().err
    assert f"Run 2 has the highest modularity (0.5). Main modularity is {modularity} and" in error
    assert message in error
    _assert_private(error)
    assert not (project / "results" / f"follow_communities_{IP}.json").exists()


@pytest.mark.parametrize(("path", "unit"), [(("primary",), "posts"), (("secondary", "quote_minus_repost"), "authors")])
def test_tampered_published_support_stops_before_null(handoff, monkeypatch, capsys, path, unit):
    project, _, _ = handoff
    published = project / "results" / f"follow_only_{IP}.json"
    result = read_json(published)
    contrast = result["rq1"]
    for field in path:
        contrast = contrast[field]
    contrast[unit] += 1
    write_json(published, result)
    monkeypatch.setattr(communities, "_pair_null", lambda *args: pytest.fail("Sampled after a failed support check"))
    with pytest.raises(SystemExit, match="1"):
        _cli(handoff)
    error = capsys.readouterr().err
    assert f"Count of {unit}" in error and "differs from the published follow-only result" in error
    _assert_private(error)
    assert not (project / "results" / f"follow_communities_{IP}.json").exists()


@pytest.mark.parametrize(("delimiter", "bom", "index"), [(",", "", None), (";", "", ""), (",", "\ufeff", "Unnamed: 0"),
                                                         (";", "\ufeff", "Unnamed: 0")])
def test_partition_csv_variants(tmp_path, delimiter, bom, index):
    main_rows = [[f" {label} ", f" {number}.0 "] for label, number in zip(MAIN, BUNDLE, strict=True)]
    run_rows = [[*[f"run-{label}"] * 10, f"{number}.00"] for label, number in zip(MAIN, BUNDLE, strict=True)]
    key = dict(zip(ARCHIVE, BUNDLE, strict=True))
    for rows, header, runs in ((main_rows, [" CoMMunity ", " ACCOUNT  "], False),
                               (run_rows, [*[f" r{i} " for i in range(10)], " aCcOuNt "], True)):
        if index is not None:
            header.insert(1, index)
            for row in rows:
                row.insert(1, "ignored index")
        data = (bom + "\r\n".join(delimiter.join(row) for row in (header, *rows[::-1]))).encode()
        assert communities._read_partitions(data, "CSV", key, (RU, tmp_path / "other"), tmp_path,
                                            runs=runs) == [(0, 0, 0, 1, 1, 1, 2)] * (10 if runs else 1)


@pytest.mark.parametrize(("data", "message"), [
    (b"account,group\n", "wrong header"),
    (b"account,account,community\n", "wrong header"),
    (b"account,community,unexpected\n", "wrong header"),
    (b"account,community\n\xff", "1 CSV is not UTF-8"),
    (b"account,community\n620001,\"unterminated", "1 malformed CSV record"),
    (b"account,community\n620001\n", "1 records with the wrong number of columns"),
    (b"account,community\n620001.1,a\n", "1 invalid account numbers"),
    (b"account,community\n620001.0,a\n620001,a\n", "1 duplicate accounts"),
    (b"account,community\n620001,a\n620002,  \n", "1 empty community values"),
    (b"account,community\n620001,a\n", "1 missing accounts, 0 extra accounts"),
    (b"account,community\n620001,a\n620003,b\n", "1 missing accounts, 1 extra accounts"),
    (b"account,community\n620001,a\n620002,a\n620003,b\n", "0 missing accounts, 1 extra accounts"),
])
def test_bad_partition_csv_reports_counts_without_ids(tmp_path, data, message):
    key = dict(zip(ARCHIVE[:2], BUNDLE[:2], strict=True))
    with pytest.raises(ValueError, match=message) as error:
        communities._read_partitions(data, "Communities", key, (RU, tmp_path / "other"), tmp_path)
    _assert_private(str(error.value))


def test_wrong_topic_bad_run_count_and_private_paths(handoff, capsys):
    project, main, runs = handoff
    _write_runs(runs, count=9)
    with pytest.raises(SystemExit, match="1"):
        _cli(handoff, "--runs", runs)
    assert "9 runs, expected exactly 10" in capsys.readouterr().err
    _write_runs(runs)
    for path in (main, runs):
        complete = path.read_text().splitlines(keepends=True)
        path.write_text("".join(complete[:-1]), encoding="utf-8")
        with pytest.raises(SystemExit, match="1"):
            _cli(handoff, "--runs", runs)
        error = capsys.readouterr().err
        assert "1 missing accounts, 0 extra accounts" in error
        assert f"other topic's bundle ({RU})" in error
        _assert_private(error)
        path.write_text("".join(complete), encoding="utf-8")
    inside = project / main.name
    copyfile(main, inside)
    for command in ([str(inside)], [str(main), "--runs", str(inside)]):
        with pytest.raises(SystemExit, match="1"):
            cli.main(["follow-communities", "--topic", IP, "--communities", *command])
        error = capsys.readouterr().err
        assert "1 CSV must lie outside the project folder" in error
        _assert_private(error)
    assert not (project / "results" / f"follow_communities_{IP}.json").exists()


def test_sizes_and_undirected_empty_graph():
    follow = nx.empty_graph(25)
    summary = communities._partition_summary(follow, (0,) * 10 + (1,) * 12 + (2, 3, 4), None)
    assert summary["community_sizes_at_least_10"] == [12, 10]
    assert summary["accounts_in_smaller_communities"] == 3
    assert summary["isolates"] == 25
    assert summary["modularity"] is None


def test_bundle_accounts_must_equal_retained_cohort(handoff, capsys):
    project, main, _ = handoff
    key = (DataPaths(main.parent / "private").derived / "stance_keys" / communities.BUNDLE
           / f"accounts_{IP}.csv")
    key.write_text(key.read_text().replace(str(ARCHIVE[0]), "901099"), encoding="utf-8")
    with pytest.raises(SystemExit, match="1"):
        _cli(handoff)
    error = capsys.readouterr().err
    assert "Bundle account key: 1 missing accounts, 1 extra accounts" in error
    _assert_private(error)
    assert "901099" not in error
    assert not (project / "results" / f"follow_communities_{IP}.json").exists()


def test_three_community_null_against_exact_digraphs_and_fixed_degrees(monkeypatch):
    codes = np.array([0, 0, 1, 2])
    arcs = np.array([(0, 1), (1, 2), (2, 3), (3, 0)])
    graph = DirectedGraph(arcs, np.zeros(4))
    settings = load_nulls()
    settings = replace(settings, pair=replace(settings.pair, thin_sweeps=12))
    exact = [np.mean(codes != codes[list(heads)]) for heads in permutations(range(4))
             if all(tail != head for tail, head in enumerate(heads))]
    assert len(exact) == 9
    assert np.mean(exact) == pytest.approx(5 / 6)
    sampler = communities.sample_pair_null

    def checked_sample(*args, **kwargs):
        for draw in sampler(*args, **kwargs):
            tails, heads = draw.graph.arcs.T
            assert sorted(tails) == sorted(heads) == list(range(4))
            assert not np.any(tails == heads)
            assert len(set(zip(tails, heads))) == 4
            yield draw

    monkeypatch.setattr(communities, "sample_pair_null", checked_sample)
    draws = list(communities._crossing_draws(graph, codes, settings))
    assert len(draws) == 2048
    assert all(draw.graph is None for draw in draws)
    assert np.mean([draw.cross_share for draw in draws]) == pytest.approx(np.mean(exact), abs=.01)


def test_two_communities_equal_existing_sampler_draw_by_draw():
    arcs = np.array([(0, 1), (0, 3), (1, 4), (2, 3), (3, 0), (4, 2)])
    sides = np.array([0, 0, 0, 1, 1])
    settings = load_nulls()
    settings = replace(settings, pair=replace(settings.pair, samples_per_chain=32))
    existing = sample_pair_null(DirectedGraph(arcs, sides), settings, track_overlap=True)
    actual = communities._crossing_draws(DirectedGraph(arcs, np.zeros(5)), sides, settings)
    for draw, expected in zip(actual, existing, strict=True):
        assert draw.cross_share == expected.cross_share
        assert replace(draw, cells=expected.cells) == expected


def test_null_diagnostics_doubling_and_seed(monkeypatch):
    settings = load_nulls()
    settings = replace(settings, pair=replace(settings.pair, samples_per_chain=8))
    monkeypatch.setattr(communities, "MAX_DRAWS_PER_CHAIN", 32)
    arcs = np.array([(0, 1), (1, 2), (2, 3), (3, 0)])
    result = communities._pair_null("quote", arcs, np.array([0, 0, 1, 2]), .75, settings)
    assert result["analytic_stub_share"] == .625
    assert result["trial_seed"] == int(np.random.SeedSequence(
        settings.seed, spawn_key=(LAYERS.index("quote"),)).generate_state(1)[0])
    assert [trial["draws_per_chain"] for trial in result["trials"]] == [8, 16, 32]
    for trial in result["trials"]:
        assert trial["interval_status"] == "uncalibrated"
        assert trial["tail_probability"] is trial["null_interval"] is None
        assert all(trial["checks"].values())
        for trace, final in zip(trial["cross_share_traces"], result["trials"][-1]["cross_share_traces"], strict=True):
            assert trace == final[:len(trace)]
