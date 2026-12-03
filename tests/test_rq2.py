import duckdb
import pytest

from wtad import rq2
from wtad.agreement import MINIMUM_CATEGORY_COUNT, wilson
from wtad.cli import main
from wtad.coding_roster import CODERS, inbox, sheet_name
from wtad.config import DataPaths
from wtad.pass1_state import read_json
from wtad.pass2_sheets import write_csv
from wtad.rq2_stats import _estimate, agreement, count_interval


def test_rq2_requires_frozen_plan_and_existing_stance(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(rq2, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("WTAD_DATA_ROOT", str(tmp_path / "private"))
    plan = tmp_path / "analysis_plan.md"
    plan.write_text("**NOT FROZEN.**\nMentioning FROZEN in prose is insufficient.\n", encoding="utf-8")
    with pytest.raises(SystemExit) as refusal:
        main(["rq2-sheets", "--topic", rq2.TOPICS[0]])
    assert refusal.value.code == 1
    assert "affirmative FROZEN marker" in capsys.readouterr().err
    plan.write_text("FROZEN 2026-12-06\n", encoding="utf-8")
    with pytest.raises(SystemExit) as refusal:
        main(["rq2-sheets", "--topic", rq2.TOPICS[0]])
    assert refusal.value.code == 1
    assert "Missing approved stance labels" in capsys.readouterr().err
    assert not (tmp_path / "private").exists()


def test_rq2_sampling_is_stable_and_redistributes_spare_within_places():
    rows = [(cell, index) for cell, size in zip(rq2.CELLS, (31, 0, 3, 0, 50, 3), strict=True)
            for index in range(size)]
    cells, ids = map(list, zip(*rows, strict=True))
    with duckdb.connect() as db:
        load_rows = "CREATE OR REPLACE TABLE frame AS SELECT unnest(?::VARCHAR[]) cell, unnest(?::BIGINT[]) source_post_id"
        db.execute(load_rows, [cells, ids])
        sample, counts = rq2._draw_cells(db, rq2.TOPICS[0])
        db.execute(load_rows, [cells[::-1], ids[::-1]])
        assert (sample, counts) == rq2._draw_cells(db, rq2.TOPICS[0])
    assert [counts[cell]["drawn"] for cell in rq2.CELLS] == [30, 0, 3, 0, 37, 3]
    assert counts["reply:B→A"]["inclusion_probability"] is None
    assert counts["quote:A→B"]["under_30"] and counts["quote:A→B"]["census"]
    assert counts["reply:within"]["sampling_fraction"] == 37 / 50


def test_rq2_exact_bounds_and_undefined_kappa():
    assert count_interval(5, 5, 0, .05) == (0, 0)
    assert count_interval(20, 10, 0, .05) == (0, 4)
    assert count_interval(20, 10, 10, .05) == (16, 20)
    assert count_interval(100, 10, 5, .05) == (20, 80)
    for variable, result in agreement([], rq2.TOPICS[0]).items():
        assert result["raw_agreement"]["estimate"] is None
        assert result["cohens_kappa"]["bootstrap_95"] is None
        assert result["labels"] == list(rq2.VARIABLES[variable])


def test_sparse_agreement_uses_both_coder_margins_and_paired_wilson():
    common = {"position": "agreement/support", "hostility": "no", "context_sufficient": "no"}
    positive = common | {"context_sufficient": "yes"}
    minimum = MINIMUM_CATEGORY_COUNT
    pairs = [(common, common)] * 20 + [(positive, positive)] * (minimum - 1) + [(positive, common)]
    result = agreement(pairs, rq2.TOPICS[0])
    context = result["context_sufficient"]
    assert context["kappa_reporting"]["triggering_prevalence"] == {
        CODERS[0]: {}, CODERS[1]: {"yes": {"estimate": (minimum - 1) / len(pairs),
                                       "numerator": minimum - 1, "denominator": len(pairs)}}}
    assert context["cohens_kappa"]["estimate"] is None
    assert context["cohens_kappa"]["bootstrap_draws"] == 0
    assert context["raw_agreement"]["wilson_95"] == wilson((len(pairs) - 1) / len(pairs), len(pairs))
    by_category = context["specific_agreement"]
    assert by_category["no"]["estimate"] == pytest.approx(40 / 41)
    assert by_category["yes"]["estimate"] == pytest.approx(2 * (minimum - 1) / (2 * minimum - 1))
    assert by_category["yes"]["wilson_95"] == pytest.approx(
        [2 * bound / (1 + bound) for bound in wilson((minimum - 1) / minimum, minimum)])
    assert result["position"]["specific_agreement"]["unclear"]["wilson_95"] is None
    at_boundary = agreement(pairs + [(common, positive)], rq2.TOPICS[0])["context_sufficient"]
    assert at_boundary["kappa_reporting"]["status"] == "reported"
    assert at_boundary["cohens_kappa"]["bootstrap_method"] == "bca"
    assert at_boundary["cohens_kappa"]["bootstrap_95"] is not None


def test_rq2_unequal_sampling_recovers_known_weighted_population_rate():
    reply, quote = rq2.WITHIN_CELLS
    counts = {reply: {"population": 300, "drawn": 20, "inclusion_probability": 20 / 300, "census": False},
              quote: {"population": 40, "drawn": 20, "inclusion_probability": 20 / 40, "census": False}}
    result = _estimate(counts, {reply: 20, quote: 0}, rq2.WITHIN_CELLS, alpha=.05)
    assert result["sample_hits"] / result["sample_size"] == 0.5
    assert result["weighted_hits"] == 300
    assert result["estimate"] == 300 / 340
    assert result["ci_95"][0] < 300 / 340 < result["ci_95"][1]


@pytest.mark.slow
@pytest.mark.parametrize(("mode", "paired_rows"), [(None, 77), ("all", 154)])
def test_rq2_blinding_snapshot_and_planted_agreement(tmp_path, mode, paired_rows):
    from collections import Counter
    from math import ceil, floor

    from wtad.coding_outboxes import build_outboxes
    from wtad.config import PROJECT_ROOT
    from wtad.rq2_synthetic import TOPIC, complete_sheets, fixture

    paths = DataPaths(tmp_path)
    truth, _ = fixture(paths)
    stance = rq2.stance_path(paths, TOPIC)
    manifest = rq2.generate_sheets(paths, TOPIC, stance, mode, "synthetic")
    sheets, keys = rq2.directories(paths, TOPIC)
    build_outboxes(paths, paths)
    for person in manifest["coder_names"].values():
        folder = paths.derived / "outbox" / person.lower()
        assert (folder / sheet_name(person, "rq2", TOPIC)).is_file()
        assert (folder / "rq2_codebook_v0.md").read_bytes() == (PROJECT_ROOT / "docs/rq2_codebook_v0.md").read_bytes()
        assert "Friday 18 December" in (folder / f"README_{person.upper()}.txt").read_text(encoding="utf-8")
    harry, teammate = (rq2._keys(keys, coder, manifest) for coder in rq2.CODERS)
    assert len(harry) == 154 and len(teammate) == paired_rows
    teammate_events = [rq2._event(row) for row in teammate]
    teammate_set = set(teammate_events)
    assert teammate_set <= {rq2._event(row) for row in harry}
    assert teammate_events != [rq2._event(row) for row in harry if rq2._event(row) in teammate_set]
    share = 0.5 if mode is None else 1.0
    overlap = manifest["coder_b_subset"]
    assert overlap["share"] == share
    actual = Counter(row["cell"] for row in teammate)
    for cell, stratum in overlap["strata"].items():
        quota = manifest["cells"][cell]["drawn"] * share
        assert actual[cell] == stratum["drawn"] and actual[cell] in (floor(quota), ceil(quota))
        assert stratum["inclusion_probability"] == share
    if mode is None:
        # Fresh IDs do not affect the seeded assignment of events or the order.
        replay = DataPaths(tmp_path / "replay")
        replay_manifest = rq2.generate_sheets(replay, TOPIC, stance, mode, "synthetic", source=paths)
        replay_keys = rq2.directories(replay, TOPIC)[1]
        assert [rq2._event(row) for row in rq2._keys(replay_keys, CODERS[1], replay_manifest)] == teammate_events
    assert {row["display_id"] for row in harry}.isdisjoint(row["display_id"] for row in teammate)
    assert teammate_events != [rq2._event(row) for row in harry if rq2._event(row) in teammate_set]
    person = manifest["coder_names"][CODERS[0]]
    name = sheet_name(person, "rq2", TOPIC)
    blank = rq2._read_csv(sheets / name, rq2.SHEET_FIELDS)
    assert all(not row["position"] and "cell" not in row and "actor" not in row for row in blank)
    with pytest.raises(FileNotFoundError):
        rq2.evaluate(paths, TOPIC)
    assert not (keys / "pre_adjudication.json").exists()
    planted_agreement = complete_sheets(paths, truth)
    if mode is None:
        second_person = manifest["coder_names"][CODERS[1]]
        folder = inbox(paths, second_person)
        returned = folder / sheet_name(second_person, "rq2", TOPIC)
        completed = rq2._read_csv(returned, rq2.SHEET_FIELDS)
        outsider = next(row for row in harry if rq2._event(row) not in teammate_set)
        write_csv(returned, rq2.SHEET_FIELDS, [completed[0] | {"display_id": outsider["display_id"]}, *completed[1:]])
        with pytest.raises(ValueError, match="one response per display ID"):
            rq2.evaluate(paths, TOPIC)
        assert not (keys / "pre_adjudication.json").exists()
        write_csv(returned, rq2.SHEET_FIELDS, completed)
        (folder / sheet_name(second_person, "rq2", TOPIC)).rename(folder / "teammate.csv")
        with pytest.warns(UserWarning, match=r"Legacy return teammate\.csv.*coder_B"):
            first = rq2.evaluate(paths, TOPIC)
    else:
        first = rq2.evaluate(paths, TOPIC)
    assert first["paired_rows"] == paired_rows
    for variable, planted in planted_agreement.items():
        recovered = first["agreement"][variable]
        assert recovered["raw_agreement"]["estimate"] == pytest.approx(planted["raw_agreement"], abs=1e-12, rel=0)
        assert recovered["confusion_matrix"] == planted["confusion_matrix"]
        kappa = recovered["cohens_kappa"]
        table = planted["confusion_matrix"]
        row_totals = [sum(row) for row in table]
        col_totals = [sum(col) for col in zip(*table, strict=True)]
        if min(*row_totals, *col_totals) >= MINIMUM_CATEGORY_COUNT:
            assert kappa["estimate"] == pytest.approx(planted["cohens_kappa"], abs=1e-12, rel=0)
            lower, upper = kappa["bootstrap_95"]
            assert lower <= planted["cohens_kappa"] <= upper
        else:
            assert kappa["estimate"] is kappa["bootstrap_95"] is None
            for i, label in enumerate(rq2.VARIABLES[variable]):
                denominator = row_totals[i] + col_totals[i]
                expected = 2 * table[i][i] / denominator if denominator else None
                assert recovered["specific_agreement"][label]["estimate"] == expected
    assert first["agreement"]["position"]["raw_agreement"]["agreed"] == paired_rows - paired_rows // 5
    assert first["estimates"]["overall"]["position"]["unclear"]["sample_size"] == 154
    rate = first["estimates"]["overall"]["position"]["unclear"]
    expected = sum(1 / float(row["inclusion_probability"]) for row in harry
                   if truth[rq2._event(row)]["position"] == "unclear")
    assert rate["weighted_hits"] == pytest.approx(expected)
    assert first["estimates"]["by_cell"].keys() == manifest["cells"].keys()
    snapshot = read_json(keys / "pre_adjudication.json")
    assert len(snapshot["labels"][CODERS[0]]) == 154
    assert read_json(keys / "evaluation_receipt.json")["coder_names"] == manifest["coder_names"]
    assert first["primary_coder"] == CODERS[0]
    (keys / "adjudication.csv").write_text("Already adjudicated", encoding="utf-8")
    write_csv(inbox(paths, person) / name, rq2.SHEET_FIELDS, blank)
    assert rq2.evaluate(paths, TOPIC) == first
    assert (keys / "adjudication.csv").read_text(encoding="utf-8") == "Already adjudicated"
    assert rq2.generate_sheets(paths, TOPIC, stance, mode, "synthetic") == manifest
    with pytest.raises(ValueError, match="already exists"):
        rq2.generate_sheets(paths, TOPIC, stance, "all" if mode is None else "half", "synthetic")
