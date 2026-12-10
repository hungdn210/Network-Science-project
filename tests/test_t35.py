from itertools import combinations, product

import numpy as np
import pytest
from scipy.stats import chisquare

from tests.test_t23 import fixture
from wtad import cli, follow_null as null, proximity
from wtad.pass1_state import read_json, write_json
from wtad.rq1 import Interaction, LAYERS


def _scratch(network):
    size = 2 * np.diff(network.offsets).max()
    return (np.zeros(len(network.column_degrees), dtype=np.uint8),
            np.empty(size, dtype=np.int32), np.empty(size, dtype=np.int64))


def _advance(network, links, scratch, rng, trades):
    null._advance(links, network.offsets, network.self_columns, *scratch, rng, trades)


def _network(lists):
    return null._network(np.arange(len(lists)), [np.asarray(row, dtype=np.int32) for row in lists])


@pytest.mark.slow
def test_uniformity_with_forbidden_self_follows():
    network = _network([[1, 3], [2], [0]])
    degrees = np.diff(network.offsets)
    rows = [list(combinations([c for c in range(4) if c != i], size)) for i, size in enumerate(degrees)]
    states = {matrix: 0 for matrix in product(*rows)
              if np.array_equal(np.bincount(np.concatenate(matrix), minlength=4), network.column_degrees)}
    assert len(states) > 2
    links, scratch = network.links.copy(), _scratch(network)
    rng = np.random.default_rng(301)
    for _ in range(12_000):
        _advance(network, links, scratch, rng, 30)
        matrix = tuple(tuple(sorted(links[a:b])) for a, b in zip(network.offsets[:-1], network.offsets[1:]))
        states[matrix] += 1
    assert all(states.values())
    assert chisquare(list(states.values())).pvalue > .01


def _random_lists(degrees, columns, rng):
    lists = []
    for i, degree in enumerate(degrees):
        row = rng.choice(columns - 1, degree, replace=False)
        lists.append(row + (row >= i))
    return lists


def test_exact_degrees_and_no_self_follows():
    rng = np.random.default_rng(501)
    lists = _random_lists(rng.integers(1, 100, size=250), 700, rng)
    network = _network(lists)
    assert np.count_nonzero(network.self_columns >= 0) > 100
    links, scratch = network.links.copy(), _scratch(network)
    for _ in range(12):
        _advance(network, links, scratch, rng, 5 * len(lists))
        rows = [links[a:b] for a, b in zip(network.offsets[:-1], network.offsets[1:])]
        assert [len(set(row)) for row in rows] == list(map(len, lists))
        assert all(own not in row for own, row in zip(network.self_columns, rows, strict=True))
        assert np.array_equal(np.bincount(links), network.column_degrees)
        checks = null._inspect(links, network.links, network.offsets, np.diff(network.offsets),
                               network.column_degrees, network.self_columns, True)
        assert checks[:4] == (True,) * 4
        originals = np.split(network.links, network.offsets[1:-1])
        assert checks[4] == sum(len(set(a) & set(b)) for a, b in zip(originals, rows, strict=True))


def test_adjusted_sizes_and_overlaps():
    network = _network([[1, 3, 4], [0, 3], [0], [1, 2]])
    pairs, order = null._ordered_pairs(np.array([[0, 1], [2, 0], [3, 2], [1, 0]]), network.offsets)
    sizes, common = null._overlaps(network.links, network.offsets, network.self_columns,
                                  len(network.column_degrees), pairs, order)
    assert sizes.tolist() == [[2, 1], [3, 0], [1, 1], [2, 1]]
    assert common.tolist() == [1, 0, 0, 1]


def test_fast_percentiles_equal_assign_strata():
    rng = np.random.default_rng(1002)
    for n in (70, 600, 2700):
        sizes = rng.integers(0, 2 ** rng.integers(1, 17, (n, 2)), dtype=np.int32)
        sizes[n // 2:] = rng.integers(32, 64, (n - n // 2, 2))
        common = rng.integers(0, 1 + np.minimum(sizes.min(axis=1), 12), dtype=np.int32)
        rows = [{"actor_followees": int(a), "target_followees": int(b),
                 "common_followees": int(c) if a and b else None, "adamic_adar": None,
                 "trimmed_common_followees": None, "jaccard": None}
                for (a, b), c in zip(sizes, common, strict=True)]
        bins = proximity.assign_strata(rows)[proximity.PRIMARY]
        np.testing.assert_array_equal(null._percentiles(sizes, common, 100),
                                      [row.get("overlap_percentile", np.nan) for row in rows])
        if n > 100:
            assert "1:5:5" in bins
            assert any(not key.startswith("1:") for key in bins)


def _layers(reply, repost, quote=()):
    return {name: [Interaction(a, b, name, p) for a, b, p in rows]
            for name, rows in (("reply", reply), ("repost", repost), ("quote", quote))}


def test_weighted_gap_matches_hand_calculation_and_drops_missing():
    layers = _layers([(1, 0, 100), (1, 0, 100), (2, 0, 100), (1, 0, 101), (1, 0, 102)],
                     [(2, 0, 100), (3, 0, 100), (4, 0, 101)])
    posts, support = null._posts(layers, {(i, 0): i - 1 for i in range(1, 5)})
    assert support == (2, 1)
    p = np.array([.8, .4, .2, .1])
    weights = null._weights(*posts, ~np.isnan(p))
    assert weights.tolist() == [.75, 0., -.25, -.5]
    post_100 = (.8 + .4) / 2 - (.4 + .2) / 2
    post_101 = .8 - .1
    assert null._gap(p, weights) == pytest.approx(100 * (post_100 + post_101) / 2)
    for i, expected in ((1, 65), (0, 10)):
        missing = p.copy()
        missing[i] = np.nan
        assert null._gap(missing, null._weights(*posts, ~np.isnan(missing))) == pytest.approx(expected)


def _plant():
    n = 36
    network = _network([list(range(100 + 8 * (a // 12), 108 + 8 * (a // 12))) for a in range(n)])
    layers = _layers([((a // 12) * 12 + (a + i) % 12, a, a) for a in range(n) for i in (1, 2, 3)],
                     [((a + i) % n, a, a) for a in range(n) for i in (12, 13, 14)],
                     [((a + 4) % n, a, a) for a in range(n)])
    pairs = sorted({(e.actor, e.target) for layer in LAYERS for e in layers[layer]})
    posts, _ = null._posts(layers, {pair: i for i, pair in enumerate(pairs)})
    return network, np.asarray(pairs, dtype=np.int32), posts


def test_planted_gap_and_null_generated_observations():
    schedule = null._Schedule(draws=250)
    network, pairs, posts = _plant()
    weights = null._weights(*posts, np.ones(len(pairs), dtype=bool))
    ordered, order = null._ordered_pairs(pairs, network.offsets)

    def score(links):
        return null._gap(null._score(network, links, ordered, order, 100), weights)

    chains = [null._sample_chain(network, pairs, 100, posts, weights, schedule, seed, None, None)
              for seed in np.random.SeedSequence(schedule.seed).spawn(schedule.chains)]
    report = null._summarize(chains, score(network.links), schedule)
    assert report["observed_gap"] > report["null_interval_95"][1]
    assert report["validated"]
    assert report["tail_probability"] == 1 / 1001
    for seed in (9, 18, 53, 61):
        links = network.links.copy()
        _advance(network, links, _scratch(network), np.random.default_rng(seed), 30 * 36)
        control = null._summarize(chains, score(links), schedule)
        assert .025 < control["tail_probability"] < .975


def test_failed_diagnostics_keep_distribution_without_tail():
    chains = [{"draws": [{"gap": 4., "checks": dict.fromkeys(
        ("row_sums", "column_sums", "no_self_follow", "binary"), True)}] * 250} for _ in range(4)]
    report = null._summarize(chains, 5., null._Schedule())
    assert report["null_interval_95"] == [4., 4.]
    assert not report["validated"]
    assert report["tail_probability"] is None
    assert len(report["validation_reasons"]) == 2


def test_draws_count_newly_undefined_pairs():
    network = _network([[3, 4], [4], [0, 4], [1, 5]])
    pairs = np.array([[1, 0], [2, 0], [3, 0]], dtype=np.int32)
    posts = (np.array([0, 2, 3]), np.arange(3, dtype=np.int32))
    weights = null._weights(*posts, np.ones(3, dtype=bool))
    chain = null._sample_chain(network, pairs, 1, posts, weights, null._Schedule(draws=60),
                               np.random.SeedSequence(707), None, None)
    assert {draw["undefined_pairs"] for draw in chain["draws"]} == {0, 1}
    assert all(draw["gap"] is not None for draw in chain["draws"])


def test_resume_and_repeat_are_identical(tmp_path, monkeypatch):
    network, pairs, posts = _plant()
    schedule = null._Schedule(chains=1, draws=8)
    seed = np.random.SeedSequence(schedule.seed).spawn(1)[0]
    weights = null._weights(*posts, np.ones(len(pairs), dtype=bool))
    key = null._checkpoint_key(network, pairs, 100, posts, schedule)
    checkpoint = tmp_path / "draws.json"

    def sample(path):
        return null._sample_chain(network, pairs, 100, posts, weights, schedule, seed, path, key)["draws"]

    def interrupt(path, data):
        write_json(path, data)
        if len(data["draws"]) == 3:
            raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(null, "write_json", interrupt)
        with pytest.raises(InterruptedError):
            sample(checkpoint)
    saved = read_json(checkpoint)["draws"]
    assert len(saved) == 3
    resumed = sample(checkpoint)
    assert resumed[:3] == saved
    assert sample(checkpoint) == resumed
    def data(draws):
        return [{key: value for key, value in draw.items() if key != "seconds"} for draw in draws]

    assert data(resumed) == data(sample(None)) == data(sample(None))


def test_guard_refuses_proposed_and_pilot_has_only_operational_output(tmp_path, monkeypatch, capsys):
    project, paths = fixture(tmp_path, monkeypatch)
    plan = project / "analysis_plan.md"
    contents = "FROZEN 2026-12-10\nG2 FOLLOW_ONLY israel_palestine 2026-12-10\n\n## 13. Amendment\n"
    plan.write_text(contents + "Status: **PROPOSED**\n\n## 14. Other\nStatus: **APPROVED 2026-12-10**\n",
                    encoding="utf-8")
    with pytest.raises(SystemExit, match="1"):
        cli.main(["follow-null", "--topic", "israel_palestine"])
    assert "follow-null:" in capsys.readouterr().err
    approved = contents + "Status: **APPROVED 2026-12-10**\n"
    null.require_follow_amendment(approved)
    assert cli.main(["follow-index"]) == 0
    assert cli.main(["proximity", "--topic", "israel_palestine"]) == 0
    capsys.readouterr()
    with monkeypatch.context() as patch:
        patch.setattr(null, "_posts", lambda *_: pytest.fail("Pilot assembled gap weights"))
        assert cli.main(["follow-null", "--topic", "israel_palestine", "--pilot"]) == 0
    output = project / "results/follow_null_israel_palestine.json"
    assert capsys.readouterr().out.strip() == str(output)
    report = read_json(output)
    assert set(report) == {"chains", "input_seconds", "elapsed_seconds", "peak_rss_upper_bound_bytes"}
    assert len(report["chains"]) == 4
    for chain in report["chains"]:
        assert set(chain) == {"chain", "draws", "warmup_trades", "warmup_seconds",
                              "replay_seconds", "elapsed_seconds", "peak_rss_bytes"}
        assert len(chain["draws"]) == 2
        for draw in chain["draws"]:
            assert set(draw) == {"trades", "checks", "seconds"}
            assert all(draw["checks"].values())
    assert not list((paths.derived / "follow/israel_palestine/follow_null").glob("*/draws.json"))

    plan.write_text(approved, encoding="utf-8")
    with pytest.raises(SystemExit, match="1"):
        cli.main(["follow-null", "--topic", "israel_palestine"])
    assert "tier (a) posts" in capsys.readouterr().err
    monkeypatch.setattr(null, "PRIMARY_SUPPORT", (2, 2))
    monkeypatch.setattr(null, "_DEFAULT_SCHEDULE", null._Schedule(draws=4))
    assert cli.main(["follow-null", "--topic", "israel_palestine"]) == 0
    report = read_json(output)
    assert report["reference_pairs"] == report["pairs_excluded_in_observed_network"] == 3
    assert report["observed_gap"] == report["primary_gap_all_retained_reference"] == 0.
    assert all(report["checks"].values())
    assert all(len(chain["draws"]) == 4 for chain in report["chains"])
    assert len(list((paths.derived / "follow/israel_palestine/follow_null").glob("*/draws.json"))) == 4


@pytest.mark.slow
def test_real_size_timing(tmp_path):
    rng = np.random.default_rng(1057)
    n = 7222
    degrees = np.r_[np.full(n // 2 + 1, 276), np.full(n // 2 - 2, 620), 72_671]
    remaining = 3_350_000 - degrees.sum()
    degrees[n // 2 + 1:-1] += remaining // (n // 2 - 2)
    degrees[n // 2 + 1:n // 2 + 1 + remaining % (n // 2 - 2)] += 1
    assert degrees.sum() == 3_350_000 and np.median(degrees) == 276
    network = _network(_random_lists(degrees, 240_000, rng))
    pairs = rng.integers(n, size=(158_000, 2), dtype=np.int32)
    pairs = np.unique(pairs[pairs[:, 0] != pairs[:, 1]], axis=0)[:156_404].copy()
    assert len(pairs) == 156_404
    chains = null._chains(network, pairs, 100, None, None, null._Schedule(draws=2), tmp_path)
    seconds = [sum(draw["seconds"].values()) for chain in chains for draw in chain["draws"]]
    peak = null.peak_rss_bytes() + sum(chain["peak_rss_bytes"] for chain in chains)
    print(f"Invented real-size matrix: {np.mean(seconds):.3f} seconds/draw (range {min(seconds):.3f} to "
          f"{max(seconds):.3f}); {peak / 1e9:.2f} GB summed process peaks")
