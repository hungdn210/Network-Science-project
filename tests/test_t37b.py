import json
import re
from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_pass1 import fixture_git
from tests.test_t33 import APPROVED, IP, RU, prepared
from wtad import cli, follow_exploratory as exploratory, rq3
from wtad.pass1_state import read_json, write_json
from wtad.rq1 import LAYERS, Interaction


@pytest.fixture
def bridge_graph():
    cohort = set(range(1, 101))
    background = {tuple(sorted((a, 2 + (a - 2 + offset) % 99)))
                  for a in range(2, 101) for offset in range(1, 21)}
    background.update((2, a) for a in range(3, 101))
    planted = {(1, a) for fold in (1, 2)
               for a in [a for a in range(3, 101) if rq3.pair_fold(1, a, rq3.SEED) == fold][:12]}
    edges = dict.fromkeys(LAYERS, ())
    edges["reply"] = [Interaction(a, b, "reply", i) for i, (a, b) in enumerate(sorted(background | planted))]
    scores = {pair: ("far", .1) if pair in planted else ("near", .9) for pair in background | planted}
    return edges, cohort, scores


def test_planted_low_degree_holder(bridge_graph):
    edges, cohort, scores = bridge_graph
    dyads = exploratory._scored_dyads(edges, scores)
    for fold in exploratory._prepare_folds(edges, cohort, dyads):
        degree = fold.training.total_degree
        assert degree[fold.training.accounts.index(1)] < np.median(degree)
    result = exploratory._rq2(edges, cohort, scores)
    for order in result["fold_orders"]:
        row = order["removal_curve"][0]
        low = row["low_overlap"]
        assert order["held_out_links"]["low_overlap"] == 12
        assert low["targeted_retained_share"] == 0
        assert low["high_degree_retained_share"] == 1
        assert low["targeted_minus_high_degree"]["observed"] == -1
        assert low["targeted_minus_high_degree"]["shuffle"]["interval95"][0] > -1
        assert low["targeted_shuffle"]["defined_draws"] == 500
        assert row["high_overlap"]["targeted_retained_share"] == 1
        assert row["high_overlap"]["high_degree_retained_share"] < 1


def test_random_status_usually_inside_shuffle_interval(bridge_graph):
    edges, cohort, scores = bridge_graph
    dyads = exploratory._scored_dyads(edges, scores)
    folds = exploratory._prepare_folds(edges, cohort, dyads)
    statuses = np.array([i < len(dyads) // 10 for i in range(len(dyads))])
    covered, difference_covered = 0, 0
    for seed in range(8):
        low = np.random.default_rng(seed).permutation(statuses)
        row = exploratory._evaluate_order(*folds, low)["removal_curve"][0]["low_overlap"]
        lower, upper = row["targeted_shuffle"]["interval95"]
        covered += lower <= row["targeted_retained_share"] <= upper
        comparison = row["targeted_minus_high_degree"]
        lower, upper = comparison["shuffle"]["interval95"]
        difference_covered += lower <= comparison["observed"] <= upper
    assert covered >= 6
    assert difference_covered >= 6


def test_permutations_change_only_pair_status(monkeypatch):
    edges = {
        "reply": [Interaction(1, 2, "reply", 10), Interaction(1, 2, "reply", 11), Interaction(1, 3, "reply", 12)],
        "repost": [Interaction(2, 1, "repost", 13), Interaction(1, 3, "repost", 12)],
        "quote": [Interaction(4, 2, "quote", 14), Interaction(3, 4, "quote", 15)],
    }
    cohort = {1, 2, 3, 4}
    scores = {(1, 2): ("far", .2), (2, 1): ("far", .2), (1, 3): ("near", .8), (4, 2): ("far", .3)}
    dyads = exploratory._scored_dyads(edges, scores)
    assert dyads == {(1, 2): True, (1, 3): False, (2, 4): True}
    folds = exploratory._prepare_folds(edges, cohort, dyads)
    seen = []
    count_partners = exploratory._ScoredFold.low_partners

    def check_status(fold, status):
        assert len(status) == 3 and status.sum() == 2
        seen.append((fold.number, tuple(status)))
        return count_partners(fold, status)

    def snapshot(fold):
        graph = fold.training
        return (fold.number, graph.accounts, list(graph.links), graph.in_degree.tolist(), graph.out_degree.tolist(),
                fold.link_dyads.tolist(), fold.link_ends.tolist(), fold.partner_dyads.tolist(),
                fold.partner_ends.tolist(), fold.scored_partners.tolist())

    monkeypatch.setattr(exploratory._ScoredFold, "low_partners", check_status)
    statuses = np.array(list(dyads.values()))
    before = [snapshot(fold) for fold in folds]
    exploratory._evaluate_order(*folds, statuses)
    assert len(seen) == 2 * (1 + 500)
    assert all(a[0] != b[0] and a[1] == b[1] for a, b in zip(seen[::2], seen[1::2], strict=True))
    assert len({status for _, status in seen}) == 3
    assert [snapshot(fold) for fold in folds] == before
    assert statuses.tolist() == list(dyads.values())
    assert sum(len(fold.training.links) for fold in folds) == 6
    assert sum(len(fold.link_dyads) for fold in folds) == 5
    assert sum(fold.training.total_degree.sum() for fold in folds) == 12
    for fold in folds:
        graph = fold.training
        assert all(rq3.pair_fold(graph.accounts[a], graph.accounts[b], rq3.SEED) == fold.number
                   for a, b, _ in graph.links)


def test_persistence_and_concentration():
    edges = {layer: [] for layer in LAYERS}
    scores = {}
    for hub, low_counts in enumerate(((1, 4), (1, 2), (3, 2), (4, 1), (1, 1)), start=1):
        candidates = range(1000 * hub, 1000 * (hub + 1))
        for fold, low_count in enumerate(low_counts, start=1):
            leaves = [leaf for leaf in candidates if rq3.pair_fold(hub, leaf, rq3.SEED) == fold][:5]
            for i, leaf in enumerate(leaves):
                edges["reply"].append(Interaction(hub, leaf, "reply", leaf))
                if hub != 5 or fold != 1 or i != 4:
                    scores[hub, leaf] = ("far", .1) if i < low_count else ("near", .9)
                if hub == 1 and i == 0:
                    edges["quote"].append(Interaction(leaf, hub, "quote", 20000 + leaf))
                    scores[leaf, hub] = scores[hub, leaf]
    cohort = {node for layers in edges.values() for e in layers for node in (e.actor, e.target)}
    result = exploratory._rq2(edges, cohort, scores)
    for order in result["fold_orders"]:
        row = order["persistence"]
        assert row["accounts"] == 4
        # Midrank vectors are (1.5, 1.5, 3, 4) and (4, 2.5, 2.5, 1).
        assert row["spearman"] == pytest.approx(-5 / 6)
        assert row["shuffle"]["defined_draws"] <= 500
        assert row["shuffle"]["interval95"] is not None
    concentration = result["concentration"]
    assert concentration["all_scored"]["links"] == 51
    assert concentration["low_overlap"]["links"] == 22
    assert concentration["high_overlap"]["links"] == 29
    # All scored endpoints: 12 at hub 1, 10 at hubs 2-4, 9 at hub 5,
    # 2 at each reciprocal leaf, 1 at 47 leaves and 0 at the unscored leaf.
    for group, first, top_six, weighted_sum, endpoints in (
        ("all_scored", 12, 53, 2452, 102), ("low_overlap", 7, 24, 1710, 44), ("high_overlap", 7, 30, 1926, 58),
    ):
        stats = concentration[group]["both_roles"]
        assert stats["top_share"] == pytest.approx([first / endpoints, top_six / endpoints])
        assert stats["gini"] == pytest.approx(weighted_sum / (55 * endpoints))


def test_weighting_against_hand_calculations():
    edges = {layer: [] for layer in LAYERS}
    scores = {}
    account_base, post_base = 9000000000000, 8000000000000
    for post, author, replies, reposts in (
        (1, 1, [(3, .9), (3, .9)], [(4, .1)]),
        (2, 1, [(3, .9), (5, .7)], [(4, .1), (5, .7)]),
        (3, 2, [(i, .5) for i in range(6, 11)], [(11, .6)]),
        (4, 2, [(i, .05) for i in range(12, 33)], [(11, .6)]),
        (5, 1, [(33, .3)], [(34, None)]),
    ):
        for layer, reactions in (("reply", replies), ("repost", reposts)):
            for actor, percentile in reactions:
                a, b = account_base + actor, account_base + author
                edges[layer].append(Interaction(a, b, layer, post_base + post))
                scores[a, b] = ("far" if percentile <= .5 else "near", percentile) if percentile is not None else (None, None)
    index = SimpleNamespace(users=np.array([], dtype=np.uint32))
    published = {"primary": {"estimate": 13.75, "posts": 4, "authors": 2},
                 "secondary": {"quote_minus_repost": {"estimate": None, "posts": 0, "authors": 0}}}
    descriptions = exploratory._rq1(IP, edges, scores, published, index)
    result = descriptions["rq1"]
    post = result["equal_post_weights"]
    assert post["estimate"] == pytest.approx(100 * (.8 + .4 - .1 - .55) / 4)
    assert post["author_bootstrap_pp"]["interval95"] == pytest.approx([-32.5, 60])
    reactor = result["equal_reactor_weights"]
    assert reactor["estimate"] == pytest.approx(100 * (6.05 / 29 - 2.1 / 5))
    assert reactor["scored_reactors"] == {"reply": 29, "repost": 5}
    assert reactor["author_bootstrap_pp"]["interval95"] == pytest.approx(
        [100 * (3.55 / 26 - .6), 100 * (2.5 / 3 - .9 / 3)])
    for name, expected in zip(("2", "3-5", "6-20", "more_than_20"), (80, 40, -10, -55), strict=True):
        band = result["by_scored_reactors"][name]
        assert (band["posts"], band["authors"]) == (1, 1)
        assert band["estimate"] == pytest.approx(expected)
        assert band["author_bootstrap_pp"]["interval95"] == pytest.approx([expected, expected])
    assert result["distinct_cohort_pairs"] == {
        "estimate": pytest.approx(100 * (5.45 / 29 - 1.4 / 3)), "scored_pairs": {"reply": 29, "repost": 3},
    }
    public = json.dumps(result)
    assert str(account_base)[:-2] not in public and str(post_base)[:-2] not in public
    three = descriptions["rq1_three_reactions"]
    assert (three["posts"], three["authors"]) == (0, 0)
    assert three["layer_means"] == dict.fromkeys(LAYERS)
    assert all(row["estimate"] is None and row["author_bootstrap_pp"]["defined_draws"] == 0
               for row in three["contrasts"].values())


@pytest.mark.parametrize("reverse", [("far", .3), ("near", .2), (None, None)])
def test_asymmetric_score_stops_without_identifiers(reverse):
    a, b = 9000000000001, 9000000000002
    edges = dict.fromkeys(LAYERS, ())
    edges["reply"] = [Interaction(a, b, "reply", 10), Interaction(b, a, "reply", 11)]
    with pytest.raises(RuntimeError, match=r"^Follow overlap scores disagree between directions of a cohort pair\.$"):
        exploratory._rq2(edges, {a, b}, {(a, b): ("far", .2), (b, a): reverse})


def test_cli_reproducible_and_matches_main(prepared, capsys):
    project, _ = prepared
    fixture_git(project, "init", "--quiet", "--template=")
    for topic in (IP, RU):
        assert cli.main(["follow-only", "--topic", topic]) == 0
        main_path = project / "results" / f"follow_only_{topic}.json"
        main_bytes = main_path.read_bytes()
        command = ["follow-exploratory", "--topic", topic]
        assert cli.main(command) == 0
        output = project / "results" / f"follow_exploratory_{topic}.json"
        first = output.read_bytes()
        assert cli.main(command) == 0
        assert output.read_bytes() == first
        assert main_path.read_bytes() == main_bytes
        assert not re.search(rb'"[^"]*(?:actor|target_author|author_id|post_id|account_id|text)"\s*:', first)
        main, result = read_json(main_path), read_json(output)
        assert result["status"] == "exploratory"
        assert result["role"] == main["role"]
        assert result["rq1"]["equal_post_weights"]["estimate"] == main["rq1"]["primary"]["estimate"]
        assert result["rq1"]["equal_post_weights"]["author_bootstrap_pp"] == main["rq1"]["primary"]["author_bootstrap_pp"]
        quote = result["rq1_quote_minus_repost"]["equal_post_weights"]
        reference = main["rq1"]["secondary"]["quote_minus_repost"]
        assert {key: quote[key] for key in ("estimate", "posts", "authors")} == {
            key: reference[key] for key in ("estimate", "posts", "authors")
        }
        for actual, reference in zip(result["rq2"]["fold_orders"], main["low_overlap_bridges"]["fold_orders"], strict=True):
            assert actual["held_out_links"]["low_overlap"] == reference["original_low_overlap_links"]
            for a, b in zip(actual["removal_curve"], reference["removal_curve"], strict=True):
                for key in ("targeted_retained_share", "high_degree_retained_share"):
                    assert a["low_overlap"][key] == b[key]
        assert (result["rq2"]["concentration"]["low_overlap"]["both_roles"]
                == main["rq2"]["concentration"]["both_roles"])
    assert set(capsys.readouterr().out.splitlines()) == {
        f"results/follow_{command}_{topic}.json" for topic in (IP, RU) for command in ("only", "exploratory")
    }


def test_cli_stops_on_unapproved_plan_and_primary_mismatch(prepared, capsys):
    project, _ = prepared
    plan = project / "analysis_plan.md"
    plan.write_text(APPROVED.replace("APPROVED", "PROPOSED"), encoding="utf-8")
    arguments = ["follow-exploratory", "--topic", IP]
    with pytest.raises(SystemExit, match="1"):
        cli.main(arguments)
    assert "APPROVED" in capsys.readouterr().err
    plan.write_text(APPROVED, encoding="utf-8")
    assert cli.main(["follow-only", "--topic", IP]) == 0
    path = project / "results" / f"follow_only_{IP}.json"
    main = read_json(path)
    main["rq1"]["primary"]["estimate"] += 2e-9
    write_json(path, main)
    with pytest.raises(SystemExit, match="1"):
        cli.main(arguments)
    assert "differs from the published primary result" in capsys.readouterr().err
    assert not (project / "results" / f"follow_exploratory_{IP}.json").exists()


@pytest.mark.parametrize(("key", "delta"), [("estimate", 2e-9), ("posts", 1), ("authors", 1)])
def test_cli_stops_on_quote_mismatch(prepared, capsys, key, delta):
    project, _ = prepared
    assert cli.main(["follow-only", "--topic", IP]) == 0
    path = project / "results" / f"follow_only_{IP}.json"
    main = read_json(path)
    main["rq1"]["secondary"]["quote_minus_repost"][key] += delta
    write_json(path, main)
    with pytest.raises(SystemExit, match="1"):
        cli.main(["follow-exploratory", "--topic", IP])
    assert "differs from the published quote_minus_repost result" in capsys.readouterr().err
    assert not (project / "results" / f"follow_exploratory_{IP}.json").exists()
