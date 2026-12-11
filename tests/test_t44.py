import gzip
from itertools import combinations
from time import perf_counter

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tests.test_t23 import fixture as follow_fixture
from tests.test_t33 import APPROVED, IP
from tests.test_t35 import _network, _random_lists
from wtad import cli, follow_bridge_matched as bridge, follow_null as null, proximity, rq3
from wtad import follow_null_exploratory as replay
from wtad.follow_exploratory import _ScoredFold, _prepare_folds
from wtad.pass1_state import read_json, write_json
from wtad.rq1 import Interaction, LAYERS


def _fixture(training_n, evaluation_n, training_d, evaluation_d):
    size = len(training_n)
    cohort = size + max(training_n) + max(evaluation_n)
    folds, flags, leaf_start, offset = [], [], size, 0
    for number, (partners, distant) in enumerate(((training_n, training_d), (evaluation_n, evaluation_d)), 1):
        links, cursor = [], 0
        for i, (n, d) in enumerate(zip(partners, distant, strict=True)):
            links.extend((i, leaf_start + (cursor + j) % max(partners)) for j in range(n))
            cursor += d
        ends = np.asarray(links).T
        dyads = np.arange(offset, offset + ends.shape[1])
        counts = np.bincount(ends.ravel(), minlength=cohort)
        folds.append(_ScoredFold(number, None, dyads, ends, dyads, ends, counts))
        flags.extend(j < d for n, d in zip(partners, distant, strict=True) for j in range(n))
        offset += ends.shape[1]
        leaf_start += max(partners)
    return folds, np.asarray(flags)


def _observed(folds, far):
    layout = bridge._layout(folds, np.ones(len(far), dtype=bool))
    return bridge._measure(folds, far, layout, bridge._bootstrap_streams(IP, folds))


def test_hand_worked_bins_thirds_weighted_gap_and_coverage():
    distant = [4] * 10 + [3] * 11 + [1] * 10 + [6] * 10 + [5] * 10 + [2] * 10 + [16]
    folds, far = _fixture(
        [5] * 10 + [6] * 11 + [7] * 10 + [8] * 10 + [9] * 10 + [10] * 10 + [16],
        [6] * 10 + [5] * 11 + [7] * 10 + [10] * 10 + [9] * 10 + [8] * 10 + [16],
        distant, distant,
    )
    result = _observed(folds, far)
    first, second = result["fold_orders"]
    expected = []
    for order, (a, b) in zip((first, second), ((4 / 6 - 1 / 7, .6 - .25), (.8 - 1 / 7, .75 - .2)), strict=True):
        small, large, hub = order["bins"]
        assert [(row["training_partners_min"], row["training_partners_max"], row["accounts"], row["usable"])
                for row in order["bins"]] == [(5, 7, 31, True), (8, 15, 30, True), (16, 31, 1, False)]
        assert small["gap_pp"] == pytest.approx(100 * a)
        assert large["gap_pp"] == pytest.approx(100 * b)
        assert hub["gap_pp"] is None and hub["top_1_percent_accounts"] == 1
        assert order["coverage"] == {
            "cohort_accounts": 94, "eligible_accounts": 62, "accounts_in_usable_bins": 61,
            "accounts_in_unusable_bins": 1, "evaluation_distant_dyads": 229,
            "evaluation_distant_dyads_covered": 213, "evaluation_distant_dyads_covered_share": 213 / 229,
            "top_1_percent_accounts": 1, "top_1_percent_accounts_in_usable_bins": 0,
            "top_1_percent_accounts_in_unusable_bins": 1, "top_1_percent_accounts_ineligible": 0,
        }
        expected.append(100 * (31 * a + 30 * b) / 61)
        assert order["pooled_gap_pp"] == pytest.approx(expected[-1])
    assert first["bins"][0]["high"] == pytest.approx({
        "accounts": 10, "mean_training_partners": 5, "mean_evaluation_partners": 6,
        "mean_evaluation_distant_share": 4 / 6,
    })
    assert first["bins"][0]["low"]["accounts"] == 10
    assert first["bins"][0]["low"]["mean_evaluation_partners"] == 7
    assert result["headline_gap_pp"] == pytest.approx(np.mean(expected))
    assert result["interval"]["interval95"] == pytest.approx([np.mean(expected)] * 2)
    assert result["interval"]["defined_draws"] == 999
    *_, high, low = bridge._groups([(5, 7, np.arange(31))], np.ones(31))[0]
    assert high.tolist() == list(range(10)) and low.tolist() == list(range(21, 31))


def test_one_distant_partner_is_ineligible():
    folds, far = _fixture([5] * 30 + [1], [5] * 30 + [1], [0] * 30 + [1], [0] * 30 + [1])
    result = _observed(folds, far)
    for order in result["fold_orders"]:
        assert order["coverage"]["eligible_accounts"] == 30
        assert order["coverage"]["top_1_percent_accounts_ineligible"] == 1
        assert order["coverage"]["evaluation_distant_dyads_covered_share"] == 0
        assert order["bins"][0]["high"]["mean_evaluation_distant_share"] == 0


def test_persistent_shares_and_independent_random_classes():
    counts = [8] * 1200
    distant = [7, 4, 1] * 400
    folds, planted = _fixture(counts, counts, distant, distant)
    assert _observed(folds, planted)["headline_gap_pp"] == pytest.approx(75)
    random = np.random.default_rng(80).random(len(planted)) < .5
    assert abs(_observed(folds, random)["headline_gap_pp"]) < 4


def _strata(sizes, common):
    rows = [{"actor_followees": int(a), "target_followees": int(b),
             "common_followees": int(c) if a and b else None, "adamic_adar": None,
             "trimmed_common_followees": None, "jaccard": None}
            for (a, b), c in zip(sizes, common, strict=True)]
    bins = proximity.assign_strata(rows)[proximity.PRIMARY]
    return rows, bins


def test_median_class_matches_strata_with_ties_and_sparse_bins(monkeypatch):
    monkeypatch.setattr(proximity, "MIN_BIN_PAIRS", 4)
    sizes = np.asarray([(4, 4)] * 4 + [(5, 8), (16, 16), (1, 0)])
    common = np.asarray([0, 2, 2, 2, 4, 1, 0])
    rows, bins = _strata(sizes, common)
    assert set(bins) == {"1:2:2", "2:1:1", "8:0:0"}
    assert bins["2:1:1"]["reference_pairs"] == 5
    far = np.zeros(len(common), dtype=bool)
    percentiles = null._percentiles(sizes, common, 4, far)
    np.testing.assert_array_equal(percentiles, [row.get("overlap_percentile", np.nan) for row in rows])
    assert percentiles[1] == .625 and far[1]
    assert far.tolist() == [row[proximity.PRIMARY] == "far" for row in rows]
    assert np.isnan(null._percentiles(sizes, common, 7, far)).all()
    assert not far.any()


def test_rewired_draws_match_strata_and_hold_degrees(monkeypatch):
    monkeypatch.setattr(proximity, "MIN_BIN_PAIRS", 4)
    network = _network([[1], [0, 8, 9, 10], [0, 1, 8, 9], [0, 1, 2, 8, 9, 10, 11, 12],
                        [1, 2, 8, 10, 12], [0, 3, 8, 10], [0, 1, 4, 12], [0, 3, 5, 6]])
    pairs = np.asarray([pair for pair in combinations(range(8), 2) if pair != (0, 1)] + [(2, 1)])
    dyad_rows = np.arange(len(pairs) - 1)
    reference = bridge._Reference(network, pairs, dyad_rows, 4)
    undefined_draws = []
    for links, ordered, order, checks in replay._replay_draws(network, pairs, null._Schedule(draws=12), 23):
        splits = np.split(links, network.offsets[1:-1])
        assert all(checks.values())
        assert all(len(set(row)) == n and own not in row for row, n, own in zip(
            splits, np.diff(network.offsets), network.self_columns, strict=True))
        np.testing.assert_array_equal(np.bincount(links), network.column_degrees)
        sizes, common = null._overlaps(links, network.offsets, network.self_columns,
                                      len(network.column_degrees), ordered, order)
        rows, _ = _strata(sizes, common)
        far, defined, undefined = reference.classify(links, ordered, order)
        classes = [row[proximity.PRIMARY] for row in rows]
        assert far.tolist() == [value == "far" for value in classes[:-1]]
        assert defined.tolist() == [value is not None for value in classes[:-1]]
        assert undefined == classes.count(None)
        undefined_draws.append(undefined)
    assert 0 in undefined_draws and 1 in undefined_draws


def test_undefined_dyad_changes_bin_and_coverage():
    folds, far = _fixture([8] * 30, [6] * 30, [2] * 30, [3] * 30)
    defined = np.ones(len(far), dtype=bool)
    defined[0] = far[0] = False
    layout = bridge._layout(folds, defined)
    result = bridge._measure(folds, far, layout, bridge._bootstrap_streams(IP, folds))
    assert result["headline_gap_pp"] is None
    assert result["fold_orders"][0]["coverage"]["accounts_in_unusable_bins"] == 30
    assert result["fold_orders"][1]["coverage"]["accounts_in_usable_bins"] == 30


def test_cli_same_seed_same_aggregate_json(tmp_path, monkeypatch, capsys):
    project, paths = follow_fixture(tmp_path, monkeypatch)
    (project / "analysis_plan.md").write_text(APPROVED, encoding="utf-8")
    rng = np.random.default_rng(256)
    accounts = tuple(range(3_400_000, 3_400_040))
    outside = tuple(range(4_800_000, 4_800_045))
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        for account in accounts:
            stream.writelines(f"{account},{target}\n" for target in rng.choice(7, 3, replace=False))
        stream.writelines(f"{account},{target}\n" for account in outside for target in range(8, 11))

    def event(a, b, layer):
        return {"actor": a, "target_author": b, "target_post_id": b + 5_000_000,
                "layer": layer, "time": 202402010000, "time_kind": "source_post" if layer == "repost" else "action"}

    pairs = list(combinations(accounts, 2))
    events = [event(a, b, layer) for a, b in pairs for layer in LAYERS]
    events.extend(event(b, a, "quote") for a, b in pairs[:40])
    events.extend(event(a, b, "reply") for a in outside for b in accounts)
    pass2 = paths.derived / "pass2"
    interactions = pass2 / f"interactions_{IP}.parquet"
    pq.write_table(pa.Table.from_pylist(events), interactions)
    manifest = pass2 / "pass2_manifest.json"
    record = read_json(manifest)
    record["private_output_bytes"]["interfaces"][interactions.name] = interactions.stat().st_size
    write_json(manifest, record)
    assert cli.main(["follow-index"]) == 0
    assert cli.main(["proximity", "--topic", IP]) == 0
    capsys.readouterr()
    monkeypatch.setattr(null, "_DEFAULT_SCHEDULE", null._Schedule(draws=4))
    command = ["follow-bridge-matched", "--topic", IP]
    assert cli.main(command) == 0
    name = f"follow_bridge_matched_{IP}.json"
    assert capsys.readouterr().out.strip() == f"results/{name}"
    output = project / "results" / name
    before = output.read_bytes()
    assert cli.main(command) == 0
    assert output.read_bytes() == before
    report = read_json(output)
    assert report["status"] == "exploratory"
    assert report["scored_dyads"] == len(pairs)
    assert report["null"]["directed_reference_pairs"] == len(pairs) + 40
    assert report["null"]["observed_gap"] == report["observed_cohort_reference"]["headline_gap_pp"]
    assert report["null"]["observed_gap"] is not None
    assert report["observed_cohort_reference"]["fold_orders"][0]["coverage"]["evaluation_distant_dyads"] > (
        report["observed_all_retained_reference"]["fold_orders"][0]["coverage"]["evaluation_distant_dyads"])
    assert all(len(chain["draws"]) == 4 for chain in report["null"]["chains"])
    assert len(report["null"]["chains"]) == 4
    assert all(report["null"]["checks"].values())
    assert report["null"]["tail_probability"] is None
    assert not {"actor", "target_author", "post_id", "account_id", "text"}.intersection(output.read_text().split('"'))
    assert not any(str(value).encode() in before for value in (*accounts, *outside, *(a + 5_000_000 for a in accounts)))


@pytest.mark.slow
def test_real_size_draw_timing():
    rng = np.random.default_rng(1057)
    size = 7222
    degrees = np.r_[np.full(3612, 276), np.full(3609, 618), 72_671]
    extra, leftover = divmod(3_300_000 - int(degrees.sum()), 3609)
    degrees[3612:-1] += extra
    degrees[3612:3612 + leftover] += 1
    network = _network(_random_lists(degrees, 240_000, rng))
    candidates = np.sort(rng.integers(size, size=(132_000, 2), dtype=np.int32), axis=1)
    pairs = np.unique(candidates[candidates[:, 0] != candidates[:, 1]], axis=0)[:130_000].copy()
    assert len(network.links) == 3_300_000 and len(pairs) == 130_000
    dyads = dict.fromkeys(map(tuple, pairs.tolist()), False)
    layers = dict.fromkeys(LAYERS, ())
    layers["reply"] = [Interaction(a, b, "reply", 0) for a, b in dyads]
    folds = _prepare_folds(layers, range(size), dyads)
    layout = bridge._layout(folds, np.ones(len(dyads), dtype=bool))
    reference = bridge._Reference(network, pairs, np.arange(len(pairs)), proximity.MIN_BIN_PAIRS)
    schedule = null._Schedule(draws=9)
    draws = replay._replay_draws(network, pairs, schedule, np.random.SeedSequence(schedule.seed).spawn(4)[0])

    def draw_gap(draw):
        links, ordered, order, checks = draw
        assert all(checks.values())
        far, defined, _ = reference.classify(links, ordered, order)
        assert defined.all()
        return bridge._measure(folds, far, layout)

    assert draw_gap(next(draws)) is not None
    start = perf_counter()
    gaps = [draw_gap(draw) for draw in draws]
    print(f"Invented network: {(perf_counter() - start) / len(gaps):.3f} seconds per draw in one process")
    assert len(gaps) == 8 and all(gap is not None for gap in gaps)
