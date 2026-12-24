from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from importlib.metadata import version
from itertools import combinations
import json
from math import log1p
import platform

import networkx as nx
import numpy as np
import pytest
from sklearn.metrics import adjusted_rand_score

from scripts import rq1_plain_overlap as archive
from tests.test_t45 import END, IP, RU, SECRET, did, dictionaries, save_list
from tests.test_t46 import live
from wtad import cli, follow_communities
from wtad.config import PROJECT_ROOT
from wtad.live import analysis, exploratory, randomization, sample
from wtad.live.index import LiveIndex
from wtad.pass1_state import run_lock


@pytest.fixture
def project(live):
    root = cli.PROJECT_ROOT
    config = root / "config"
    config.mkdir(parents=True)
    (root / "analysis_plan.md").write_text("Synthetic December sample for section 16.\n", encoding="utf-8")
    (config / "project.toml").write_bytes((PROJECT_ROOT / "config/project.toml").read_bytes())
    settings = (PROJECT_ROOT / "config/nulls.toml").read_text(encoding="utf-8")
    (config / "nulls.toml").write_text(settings.replace("samples_per_chain = 512", "samples_per_chain = 8", 1),
                                       encoding="utf-8")
    return root


def _generation(result, database, project, packages):
    generation = dict(result["generation"])
    assert generation.pop("day_utc") == analysis._day(END)
    assert generation == {
        "database_sha256": sha256(database.read_bytes()).hexdigest(),
        "plan_sha256": sha256((project / "analysis_plan.md").read_bytes()).hexdigest(),
        "package_versions": {"python": platform.python_version(), **{name: version(name) for name in packages}},
    }


def test_live_analysis_output_unchanged(live, project, monkeypatch):
    # Fix the chain measurements in both sides of the comparison.
    monkeypatch.setattr(randomization, "perf_counter", lambda: 1.0)
    monkeypatch.setattr(randomization, "peak_rss_bytes", lambda: 12345)
    original_run = analysis.run
    monkeypatch.setattr(analysis, "run", lambda *args, **kwargs: original_run(*args, **kwargs, now=lambda: END))
    assert cli.main(["live-analysis", "--topic", IP, "--pilot"]) == 0
    result = json.loads((project / "results" / f"live_2026_{IP}.json").read_bytes())
    _generation(result, live, project, ("wtad", "numpy", "numba", "scipy", "pyarrow"))
    del result["generation"]  # The environment-dependent fields were compared above.
    # Fingerprint of the pre-change live-analysis JSON on the same synthetic fixture.
    assert sha256(json.dumps(result, sort_keys=True).encode()).hexdigest() == (
        "07e13fb3775c1e8538e8be0969a4a5e464b9880339690420e790395963f42827"
    )


def _index(rows):
    nodes = sorted(rows)
    lists = [sorted(rows[node]) for node in nodes]
    offsets = np.r_[0, np.cumsum([len(row) for row in lists], dtype=np.int64)]
    links = np.asarray([target for row in lists for target in row], dtype=np.int32)
    return LiveIndex(np.asarray(nodes, dtype=np.int32), offsets, links, max(nodes + links.tolist(), default=0) + 1)


def test_jaccard_and_length_fit():
    rows = {1: [2, 5, 6, 9], 2: [1, 5, 8], 3: [4], 4: [3], 5: [1, 2, 3, 4], 6: []}
    pairs = [(1, 2), (2, 1), (1, 3), (2, 5), (4, 5), (5, 1), (3, 4), (5, 6)]
    metrics, empty = exploratory._pair_metrics(_index(rows), pairs)
    for reactor, author in pairs:
        a, b = set(rows[reactor]) - {author}, set(rows[author]) - {reactor}
        expected = (len(a & b) / len(a | b) if a | b else 0, len(a), len(b), not (a | b))
        args = (np.asarray(rows[reactor]), np.asarray(rows[author]), reactor, author)
        assert exploratory._overlap(*args) == archive._overlap(*args) == expected
        assert metrics[reactor, author] == (expected[0], log1p(len(a)), log1p(len(b)))
    assert empty == 1

    residuals, model = exploratory._residualize(metrics)
    y, reactor, author = np.asarray(list(metrics.values())).T
    matrix = np.transpose([np.ones(len(y)), author, reactor, reactor * author])
    beta, _, rank, _ = np.linalg.lstsq(matrix, y, rcond=None)
    assert list(residuals.values()) == pytest.approx(y - matrix @ beta, abs=1e-14)
    expected_residuals, expected_model = archive._residualize(metrics)
    assert residuals == pytest.approx(expected_residuals, abs=1e-14)
    assert model == expected_model
    assert model["fit_pairs"] == len(pairs) and model["rank"] == rank
    assert list(model["coefficients_pp"].values()) == pytest.approx(100 * beta)


def test_louvain_matches_networkx():
    karate = nx.relabel_nodes(nx.karate_club_graph(), lambda node: 2 * node + 10)
    rows = {node: [target for target in karate[node] if node < target or target % 4 == 0] + [400]
            for node in karate}
    rows.update({201: [], 200: [201]})
    expected = nx.Graph()
    expected.add_nodes_from(sorted(node for node in rows if rows[node]))
    expected.add_edges_from(sorted((a, b) for a, targets in rows.items() for b in targets if b in expected))
    graph = exploratory._follow_graph(_index(rows))
    assert list(graph) == list(expected)
    assert {node: list(graph[node]) for node in graph} == {node: list(expected[node]) for node in expected}
    positions = {node: i for i, node in enumerate(graph)}
    summary, runs = exploratory._partitions(graph, positions)
    modularities = []
    for seed, codes, report in zip(range(1, 11), runs, summary["runs"], strict=True):
        direct = nx.community.louvain_communities(expected, resolution=1, seed=seed, weight=None)
        direct.sort(key=lambda group: (-len(group), min(group)))
        direct_codes = {node: code for code, group in enumerate(direct) for node in group}
        assert codes.tolist() == [direct_codes[node] for node in graph]
        modularities.append(nx.community.modularity(expected, direct, resolution=1, weight=None))
        assert report["seed"] == seed and report["modularity"] == modularities[-1]
        assert report["elapsed_seconds"] >= 0
    assert len(set(modularities)) > 1
    assert summary["chosen_seed"] == modularities.index(max(modularities)) + 1
    assert summary["modularity"] == max(modularities)
    assert (summary["accounts"], summary["follow_links"], summary["isolates"]) == (35, 78, 1)
    ari = [adjusted_rand_score(a, b) for a, b in combinations(runs, 2)]
    assert summary["adjusted_rand_index"] == {"mean": np.mean(ari), "min": min(ari), "max": max(ari)}


def test_louvain_ties_and_graph_without_links():
    graph = nx.disjoint_union_all([nx.complete_graph(11), nx.complete_graph(10), nx.empty_graph(1)])
    summary, _ = exploratory._partitions(graph, dict(enumerate(graph)))
    assert len({report["modularity"] for report in summary["runs"]}) == 1
    assert summary["chosen_seed"] == 1
    assert summary["community_sizes_at_least_10"] == [11, 10]
    assert summary["communities"] == 3
    assert summary["accounts_in_smaller_communities"] == summary["single_account_communities"] == 1

    graph = nx.empty_graph(2)
    summary, runs = exploratory._partitions(graph, dict(enumerate(graph)))
    assert summary["chosen_seed"] == 1 and summary["modularity"] is None
    assert summary["isolates"] == 2 and all(run.tolist() == [0, 1] for run in runs)


def test_crossing_and_null_preserve_degrees(monkeypatch):
    arcs = np.array([(0, 3), (1, 3), (2, 4), (3, 1), (4, 5), (5, 0)], dtype=np.int64)
    labels = np.array([0, 0, 0, 1, 1, 1])
    groups = {"all_accounts": {"reply": arcs}}
    shares = exploratory._crossing_shares(groups, labels)
    assert shares["all_accounts"]["reply"] == sum(labels[a] != labels[b] for a, b in arcs) / len(arcs)

    degrees = [np.bincount(column, minlength=len(labels)).tolist() for column in arcs.T]
    draw_count = 0
    original = follow_communities.sample_pair_null

    def checked(*args, **kwargs):
        nonlocal draw_count
        for draw in original(*args, **kwargs):
            edges = draw.graph.arcs
            assert [np.bincount(col, minlength=len(labels)).tolist() for col in edges.T] == degrees
            assert len(set(map(tuple, edges))) == len(arcs) and all(a != b for a, b in edges)
            draw_count += 1
            yield draw

    monkeypatch.setattr(follow_communities, "sample_pair_null", checked)
    monkeypatch.setattr(follow_communities, "MAX_DRAWS_PER_CHAIN", 8)
    settings = follow_communities.load_nulls(PROJECT_ROOT)
    settings = replace(settings, pair=replace(settings.pair, chains=2, samples_per_chain=8))
    result = exploratory._crossing_nulls(groups, labels, shares, settings)["all_accounts"]["reply"]
    last = result["null"]["trials"][-1]
    assert draw_count == 16
    assert last["checks"] == dict.fromkeys(follow_communities.CHECKS, True)
    assert result["chance"] == last["null_mean"] == pytest.approx(np.mean(last["cross_share_traces"]))
    assert result["ratio"] == shares["all_accounts"]["reply"] / last["null_mean"]


def test_ratio_uses_last_trial_and_yardstick_flags(tmp_path, monkeypatch):
    shares = {"all_accounts": {"reply": .51 / 2, "repost": .75, "quote": 0}}
    finals = {"reply": .5, "repost": .5, "quote": 0}
    monkeypatch.setattr(follow_communities, "_pair_null", lambda layer, *args: {
        "trials": [{"null_mean": .2}, {"null_mean": finals[layer]}],
    })
    arcs = {"all_accounts": dict.fromkeys(sample.LAYERS, np.empty((0, 2), dtype=np.int64))}
    crossing = exploratory._crossing_nulls(arcs, np.empty(0), shares, None)
    assert [crossing["all_accounts"][layer]["ratio"] for layer in sample.LAYERS] == [.51, 1.5, None]
    overlap = {"quote_minus_repost": {"estimate": .04}, "cohort_quote_minus_repost": {"estimate": -.61}}
    rows = exploratory._yardstick(IP, crossing, overlap)
    assert rows[0] == {"measure": "Israel–Palestine reply crossing, real / chance", "weeks": 23, "median": .59,
                       "lowest": .51, "highest": .69, "december_value": .51, "within_weekly_range": True}
    assert rows[3]["december_value"] is None and rows[4]["december_value"] is None
    results = tmp_path / "results"
    results.mkdir()
    path = results / f"live_2026_{IP}.json"
    assert exploratory._read_scores(path) == (None, None)
    expected = {"topic": IP, "mode": "complete", "database_sha256": "a", "plan_sha256": "b"}
    with pytest.raises(RuntimeError, match="is missing. Run live-analysis first"):
        exploratory._read_scores(path, expected, required=True)
    scores = {"quote_minus_repost": {"estimate": -.4}, "cohort_quote_minus_repost": {"estimate": 1}}
    path.write_text(json.dumps({"estimates": scores}), encoding="utf-8")
    rows = exploratory._yardstick(IP, crossing, overlap, exploratory._read_scores(path))
    assert [row["december_value"] for row in rows[3:5]] == [-.4, 1]
    assert [row["within_weekly_range"] for row in rows[3:5]] == [True, False]
    assert [row["weeks"] for row in exploratory._yardstick(RU, crossing, {})] == [24] * 3
    for generation in (None, "x"):
        path.write_text(json.dumps({"topic": IP, "mode": "complete", "estimates": scores, "generation": generation}),
                        encoding="utf-8")
        with pytest.raises(RuntimeError, match="no generation record"):
            exploratory._read_scores(path, expected, required=True)
    stale = {"topic": IP, "mode": "complete", "estimates": scores,
             "generation": {"database_sha256": "a", "plan_sha256": "old"}}
    path.write_text(json.dumps(stale), encoding="utf-8")
    with pytest.raises(RuntimeError, match="Run live-analysis again"):
        exploratory._read_scores(path, expected, required=True)
    stale["generation"]["plan_sha256"] = "b"
    path.write_text(json.dumps(stale), encoding="utf-8")
    assert exploratory._read_scores(path, expected, required=True) == [-.4, 1]


def test_cli_exploratory_pilot_guard_and_locks(live, project, capsys):
    command = ["live-exploratory", "--topic", IP, "--pilot"]
    with pytest.raises(SystemExit, match="2"):
        cli.main(["live-exploratory", "--pilot"])
    capsys.readouterr()
    for lock_name in (f"exploratory_{IP}", "harvest", "follows"):
        with run_lock(live.parent / lock_name), pytest.raises(SystemExit, match="1"):
            cli.main(command)
        assert "already has an active writer" in capsys.readouterr().err
    with closing(sample.connect(live)) as db:
        db.execute("DELETE FROM metadata WHERE key = 'synthetic'")
        db.commit()
    with pytest.raises(SystemExit, match="1"):
        cli.main(command)
    assert "--pilot requires a synthetic sample marker" in capsys.readouterr().err
    assert not (project / "results").exists()


def test_cli_exploratory_sample_estimates_and_privacy(live, project, tmp_path, monkeypatch, capsys):
    handle = "private-canary.example"
    with closing(sample.connect(live)) as db:
        rows = {"a": ["b", "c", "l", "m"], "b": ["c", "l", "m"], "c": ["a", "l", "n"],
                "d": ["x", "o", "p"], "x": ["o", "p"]}
        for actor, following in rows.items():
            db.execute("DELETE FROM follows WHERE did = ?", (did(actor),))
            save_list(db, actor, following)
        db.execute("INSERT INTO metadata VALUES ('handle_canary', ?)", (handle,))
        db.commit()
        scratch = tmp_path / "reference"
        scratch.mkdir()
        index, authors, posts, scores, matched, members = analysis._prepare(
            db, IP, END, scratch, pilot=True, incomplete=False, exploratory=True)

    original = exploratory.run
    monkeypatch.setattr(exploratory, "run", lambda *args, **kwargs: original(*args, **kwargs, now=lambda: END))
    monkeypatch.setattr(follow_communities, "MAX_DRAWS_PER_CHAIN", 8)
    assert cli.main(["live-exploratory", "--topic", IP, "--pilot"]) == 0
    output = project / "results" / f"live_2026_exploratory_{IP}.json"
    printed = capsys.readouterr().out
    assert printed.strip() == output.name
    raw = output.read_text(encoding="utf-8")
    assert all(token not in raw + printed for token in ("did:", "at://", handle, SECRET, '"text"', '"uri"', '"handle"'))
    result = json.loads(raw)
    assert (result["status"], result["plan_section"], result["mode"]) == ("exploratory", "16", "pilot")
    assert result["counts"]["eligible_posts"] == len(posts)
    assert result["counts"]["distinct_scored_pairs"] == len(scores)
    assert result["bootstrap"] == {"seed": 20261210, "draws": 999}
    _generation(result, live, project, ("wtad", "numpy", "numba", "scipy", "pyarrow", "networkx", "scikit-learn"))

    graph = exploratory._follow_graph(index)
    layer_pairs = {layer: {pair for reactions in posts.values() for pair in reactions.get(layer, ()) if pair in scores}
                   for layer in sample.LAYERS}
    crossing = result["crossing"]
    chosen = result["partition"]["chosen_seed"]
    for sensitivity in crossing["by_run"]["runs"]:
        seed = sensitivity["seed"]
        partition = nx.community.louvain_communities(graph, resolution=1, seed=seed, weight=None)
        same_group = {node: i for i, group in enumerate(partition) for node in group}

        def crosses(pair):
            return int(same_group[pair[0]] != same_group[pair[1]])

        for group in ("all_accounts", "cohort"):
            for layer, pairs in layer_pairs.items():
                subset = {pair for pair in pairs if group == "all_accounts" or set(pair) <= members}
                expected = sum(map(crosses, subset)) / len(subset) if subset else None
                assert sensitivity["crossing_shares"][group][layer] == expected
                if seed == chosen:
                    assert crossing["pairs"][group][layer]["crossing_share"] == expected
                    assert result["counts"]["distinct_scored_pairs_by_layer"][group][layer] == len(subset)
                    posts_in_group = sum(bool(subset.intersection(reactions.get(layer, ()))) for reactions in posts.values())
                    assert result["counts"]["posts_with_scored_pairs_by_layer"][group][layer] == posts_in_group
        for name, (left, right) in (sample.CONTRASTS | sample.COHORT_CONTRASTS).items():
            gaps = [np.mean(list(map(crosses, layers[left]))) - np.mean(list(map(crosses, layers[right])))
                    for layers in matched[name].values()]
            estimate = pytest.approx(100 * np.mean(gaps)) if gaps else None
            assert sensitivity["same_post"][name] == estimate
            if seed == chosen:
                assert crossing["same_post"][name]["estimate"] == sensitivity["same_post"][name]
                assert crossing["same_post"][name]["authors"] == len({authors[post] for post in matched[name]})

    overlap = result["plain_overlap"]
    metrics, _ = exploratory._pair_metrics(index, scores)
    for name, (left, right) in (sample.CONTRASTS | sample.COHORT_CONTRASTS).items():
        for key, column, scale in (("jaccard", 0, 100), ("reactor_log_followees", 1, 1)):
            gaps = [np.mean([metrics[pair][column] for pair in layers[left]])
                    - np.mean([metrics[pair][column] for pair in layers[right]]) for layers in matched[name].values()]
            assert overlap[key][name]["estimate"] == (pytest.approx(scale * np.mean(gaps)) if gaps else None)


def test_pilot_topic_without_scored_pairs(project):
    output = exploratory.run(RU, pilot=True, project=project, now=lambda: END)
    result = json.loads(output.read_bytes())
    assert result["counts"]["distinct_scored_pairs"] == result["counts"]["eligible_posts"] == 0
    assert result["partition"]["accounts"] == 0
    assert result["plain_overlap"]["length_model"]["fit_pairs"] == 0
    assert all(row["december_value"] is None and row["within_weekly_range"] is None for row in result["yardstick"])
