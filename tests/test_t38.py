import gzip
from types import SimpleNamespace

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tests.test_t23 import fixture as follow_fixture
from tests.test_t33 import APPROVED, IP
from tests.test_t35 import _layers, _network
from wtad import cli, follow_exploratory, follow_null as null, follow_null_exploratory as exploratory
from wtad.pass1_state import file_sha256, read_json, write_json


@pytest.fixture
def graph():
    following = [[3, 100, 101], [100, 102, 103], [0, 100, 101], [100, 104, 105],
                 [101, 104, 105], [1, 102, 104], [102, 103, 105]]
    layers = _layers([(2, 0, 50), (4, 0, 50), (2, 0, 50), (5, 1, 51), (3, 1, 51), (3, 1, 53), (2, 0, 54)],
                     [(3, 0, 50), (5, 0, 50), (6, 1, 51), (4, 1, 51), (5, 0, 52), (3, 0, 54)],
                     [(6, 0, 50), (2, 1, 51), (2, 0, 52), (6, 1, 53)])
    pairs = sorted({(edge.actor, edge.target) for edges in layers.values() for edge in edges})
    return following, layers, pairs


def _index(following):
    return SimpleNamespace(users=np.arange(len(following)), outgoing=lambda i: np.array(following[i]))


def _percentiles(network, pairs):
    ordered, order = null._ordered_pairs(np.asarray(pairs), network.offsets)
    return null._score(network, network.links, ordered, order, 1)


def test_observed_contrasts_by_hand(graph):
    following, layers, pairs = graph
    cells, support = exploratory._contrast_posts(layers, pairs, _index(following))
    # Common-followee counts of 0, 1 and 2 occur 3, 5 and 2 times in one size bin.
    percentiles = _percentiles(_network(following), pairs)
    assert percentiles.tolist() == [.9, .55, .55, .55, .55, .15, .15, .55, .15, .9]
    gaps, undefined = exploratory._gaps(percentiles, cells, exploratory._weights(cells, len(pairs)))
    assert undefined == 0
    assert support == {name: {"posts": 2 if name == "tier_b" else 3, "authors": 2} for name in gaps}
    assert gaps == pytest.approx({
        "tier_a": 100 * (.375 + .025 + .35) / 3,
        "tier_b": 100 * (.4 + .025) / 2,
        "quote_minus_repost": 100 * (-.2 + .025 + .75) / 3,
        "reply_minus_quote": 100 * (.575 + 0 - .35) / 3,
    })


def test_tier_b_keeps_real_direct_link_status_in_draw(graph, monkeypatch):
    following, layers, pairs = graph
    cells, _ = exploratory._contrast_posts(layers, pairs, _index(following))
    network = _network(following)
    rewired = following.copy()
    rewired[2], rewired[4] = [100, 101, 104], [0, 101, 105]
    # Exchange 2 -> 0 and 4 -> 104, preserving all degrees and pair percentiles.
    changed = _network(rewired)
    assert np.array_equal(_percentiles(network, pairs), _percentiles(changed, pairs))

    def trade(links, *arguments):
        if arguments[-1]:
            links[:] = changed.links

    monkeypatch.setattr(null, "_advance", trade)
    schedule = null._Schedule(warmup_per_row=0, draws=1)
    seed = np.random.SeedSequence(20261209)
    draw, = exploratory._sample_chain(network, np.asarray(pairs), 1, cells, schedule, seed)
    assert all(draw["checks"].values())
    assert draw["gaps"]["tier_b"] == pytest.approx(21.25)
    reclassified, _ = exploratory._contrast_posts(layers, pairs, _index(rewired))
    draw, = exploratory._sample_chain(network, np.asarray(pairs), 1, reclassified, schedule, seed)
    assert draw["gaps"]["tier_b"] == pytest.approx(38.75)


@pytest.fixture
def published(tmp_path, monkeypatch, graph):
    project, paths = follow_fixture(tmp_path, monkeypatch)
    (project / "analysis_plan.md").write_text(APPROVED, encoding="utf-8")
    following, layers, _ = graph
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        for actor, targets in enumerate(following):
            stream.writelines(f"{actor},{target}\n" for target in targets)
    events = [dict(actor=e.actor, target_author=e.target, target_post_id=e.post, layer=layer)
              for layer, edges in layers.items() for e in edges]
    # Keep every account active in every layer without adding matched posts.
    events.extend(dict(actor=a, target_author=int(a == 0), target_post_id=100 + 10 * i + a, layer=layer)
                  for i, layer in enumerate(layers) for a in range(len(following)))
    for row in events:
        row.update(time=202402010000, time_kind="source_post" if row["layer"] == "repost" else "action")
    pass2 = paths.derived / "pass2"
    interactions = pass2 / f"interactions_{IP}.parquet"
    pq.write_table(pa.Table.from_pylist(events), interactions)
    manifest = pass2 / "pass2_manifest.json"
    record = read_json(manifest)
    record["private_output_bytes"]["interfaces"][interactions.name] = interactions.stat().st_size
    write_json(manifest, record)
    assert cli.main(["follow-index"]) == 0
    assert cli.main(["proximity", "--topic", IP]) == 0
    assert cli.main(["follow-only", "--topic", IP]) == 0
    monkeypatch.setattr(null, "PRIMARY_SUPPORT", (3, 2))
    monkeypatch.setattr(null, "_DEFAULT_SCHEDULE", null._Schedule(draws=8))
    primary = null.run_follow_null(IP, project=project)
    return primary, project / "results" / f"follow_only_{IP}.json"


def test_cli_replays_published_chains_and_refuses_tampering(published, monkeypatch, capsys):
    primary, main = published
    results = primary.parent
    expected = read_json(primary)
    command = ["follow-null-exploratory", "--topic", IP]
    capsys.readouterr()
    assert cli.main(command) == 0
    output = results / f"follow_null_exploratory_{IP}.json"
    assert capsys.readouterr().out.strip() == str(output)
    report = read_json(output)
    assert report["status"] == "exploratory"
    assert report["generation"]["follow_null_sha256"] == file_sha256(primary)
    assert report["generation"]["follow_only_sha256"] == file_sha256(main)
    assert report["primary_gap_all_retained_reference"] == expected["primary_gap_all_retained_reference"]
    for key in ("observed_gap", "null_mean", "null_interval_95", "tail_probability", "rhat", "ess", "checks"):
        assert report["contrasts"]["tier_a"][key] == expected[key]
    for actual, reference in zip(report["chains"], expected["chains"], strict=True):
        assert actual["chain"] == reference["chain"]
        gaps = [draw["gap"] for draw in reference["draws"]]
        assert len(set(gaps)) > 1
        assert [draw["gaps"]["tier_a"] for draw in actual["draws"]] == gaps
        assert [draw["undefined_pairs"] for draw in actual["draws"]] == [d["undefined_pairs"] for d in reference["draws"]]
    assert not {"actor", "target_author", "post_id", "account_id", "text"}.intersection(output.read_text().split('"'))
    before = output.read_bytes()

    expected["chains"][-1]["draws"][-1]["gap"] += 2e-9
    write_json(primary, expected)
    monkeypatch.setattr(exploratory, "_chains", lambda *args: report["chains"])
    with pytest.raises(SystemExit, match="1"):
        cli.main(command)
    assert "A tier (a) draw differs" in capsys.readouterr().err
    assert output.read_bytes() == before

    expected["observed_gap"] += 2e-9
    write_json(primary, expected)
    output.unlink()
    monkeypatch.setattr(exploratory, "_chains", lambda *args: pytest.fail("Sampled after a failed guard"))
    with pytest.raises(SystemExit, match="1"):
        cli.main(command)
    assert "The observed tier (a) gap differs" in capsys.readouterr().err
    assert not output.exists()

    support = read_json(main)
    support["rq1"]["secondary"]["reply_minus_quote"]["authors"] += 1
    write_json(main, support)
    with pytest.raises(SystemExit, match="1"):
        cli.main(command)
    assert "Posts or authors for reply_minus_quote differ" in capsys.readouterr().err
    assert not output.exists()


def test_same_post_descriptions_and_regression(graph):
    following, layers, pairs = graph
    percentile = dict(zip(pairs, _percentiles(_network(following), pairs), strict=True))
    scores = {pair: ("near" if p >= .5 else "far", p) for pair, p in percentile.items()}
    published = {"primary": {"estimate": 25, "posts": 3, "authors": 2},
                 "secondary": {"quote_minus_repost": {"estimate": 100 * (-.2 + .025 + .75) / 3,
                                                      "posts": 3, "authors": 2}}}
    rq1 = follow_exploratory._rq1(IP, layers, scores, published, _index(following))["rq1"]
    design, outcome = [], []
    for is_reply, layer in ((1, "reply"), (0, "repost")):
        for actor, author, post in sorted({(e.actor, e.target, e.post) for e in layers[layer]}):
            if post in (50, 51, 54):
                design.append([is_reply, *(post == p for p in (50, 51, 54))])
                outcome.append(100 * percentile[actor, author])
    coefficient = np.linalg.lstsq(design, outcome, rcond=None)[0][0]
    fixed = rq1["post_fixed_effect"]
    assert fixed["estimate"] == pytest.approx(coefficient)
    assert fixed["author_bootstrap_pp"]["interval95"] == pytest.approx([2.5, (37.5 + .5 * 35) / 1.5])
    direct = rq1["direct_link_same_post"]
    assert direct["estimate"] == pytest.approx(100 / 6)
    assert direct["layer_means"] == pytest.approx({"reply": 200 / 3, "repost": 50})
    assert direct["author_bootstrap_pp"]["interval95"] == pytest.approx([0, 50])
    assert (fixed["posts"], fixed["authors"]) == (direct["posts"], direct["authors"]) == (3, 2)
    linked = rq1["linked_pairs_only"]
    assert (linked["posts"], linked["authors"]) == (2, 1)
    assert linked["estimate"] == pytest.approx(35)
    assert linked["author_bootstrap_pp"]["interval95"] == pytest.approx([35, 35])
