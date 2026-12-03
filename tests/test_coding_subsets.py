from collections import Counter
import csv
from dataclasses import replace
from math import ceil, floor

import numpy as np
import pytest

from wtad.coding_outboxes import build_outboxes
from wtad.coding_roster import CODERS, inbox, load_roster, sheet_name
from wtad.coding_subset import stratified_subset
from wtad.config import DataPaths
from wtad.pass1_state import read_json
from wtad.pass2_sheets import write_csv
from wtad.stance_eval import LABELS, evaluate_labels
from wtad.stance_sheets import SHEET_FIELDS, Settings, directories, publish_sample, sample_keys
from wtad.stance_synthetic import complete
from wtad.stance_workflow import evaluate_sheets, heldout_report


TOPIC = "israel_palestine"


def test_odd_strata_round_with_fixed_total_and_positive_marginal_probabilities():
    rows = [{"stratum": name} for name, n in (("singleton", 1), ("three", 3), ("five", 5)) for _ in range(n)]
    for seed in range(20):
        selected, subset = stratified_subset(rows, "stratum", 0.5, seed)
        assert (selected, subset) == stratified_subset(rows, "stratum", 0.5, seed)
        assert len(set(selected)) == 5
        actual = Counter(rows[i]["stratum"] for i in selected)
        for name, allocation in subset["strata"].items():
            n = allocation["population"]
            assert allocation["drawn"] == actual[name] and actual[name] in (n // 2, n // 2 + 1)
            assert allocation["inclusion_probability"] == pytest.approx((n // 2 + 2 / 3) / n)


@pytest.mark.parametrize("minority_size", [67, 100, 121])
def test_heldout_priority_allocates_across_all_18_strata(minority_size):
    strata = {side: [f"{band}:{side}:activity_{tercile}" for band in ("unclear", "outside") for tercile in range(1, 4)]
              for side in ("A", "B", "insufficient")}
    priority = set(strata["B"])
    rows = []
    for names, size in ((strata["B"], minority_size), (strata["A"] + strata["insufficient"], 200 - minority_size)):
        base, extra = divmod(size, len(names))
        rows.extend({"stratum": name} for i, name in enumerate(names) for _ in range(base + (i < extra)))
    for seed in range(10):
        selected, subset = stratified_subset(rows, "stratum", .5, seed, priority_strata=priority)
        assert len(set(selected)) == 100
        overflow = minority_size > 100
        assert subset["priority_overflow"] == overflow
        assert sum(rows[i]["stratum"] in priority for i in selected) == min(minority_size, 100)
        actual = Counter(rows[i]["stratum"] for i in selected)
        shares = {True: min(1, 100 / minority_size), False: max(0, 100 - minority_size) / (200 - minority_size)}
        for name, allocation in subset["strata"].items():
            share = shares[name in priority]
            quota = allocation["population"] * share
            assert allocation["inclusion_probability"] == share
            assert allocation["drawn"] == actual[name] and actual[name] in (floor(quota), ceil(quota))


@pytest.mark.parametrize("minority_size", [42, 125])
def test_heldout_reports_full_primary_and_weighted_overlap_from_blind_sheets(tmp_path, capsys, minority_size):
    settings = replace(Settings.load(), bootstrap_draws=100)
    names = load_roster()["heldout"]
    strata = ("unclear:A:activity_1", "outside:insufficient:activity_2", "outside:B:activity_3")
    sizes = dict(zip(strata, (60, 141 - minority_size, minority_size), strict=True))
    first_prob = dict(zip(strata, (.2, .4, .7), strict=True))
    rows = [{"user": 1000 * j + i, "evidence_ids": [1000 * j + i], "stratum": name,
             "text": "Invented evidence", "side": name.split(":")[1], "probability_a": (.6, .2, .1)[j],
             "inclusion_probability": first_prob[name]}
            for j, (name, n) in enumerate(sizes.items()) for i in range(n)]

    def issue(paths):
        sheets, keys = directories(paths, "heldout", TOPIC)
        keys.mkdir(parents=True)
        publish_sample(paths, TOPIC, "heldout", "fixture", rows, {}, names, settings.seed,
                       coder_b_share=settings.heldout_coder_b_share, minority_sides=("B",))
        return sheets, keys, [sample_keys(paths, "heldout", TOPIC, coder) for coder in CODERS]

    paths = DataPaths(tmp_path / "original")
    sheets, keys, (first, second) = issue(paths)
    _, _, (_, replay) = issue(DataPaths(tmp_path / "replay"))
    second_order = [item["user"] for item in second]
    assert second_order == [item["user"] for item in replay]
    assert [item["user"] for item in first if item["user"] in second_order] != second_order
    assert {item["display_id"] for item in first}.isdisjoint(item["display_id"] for item in second)
    assert [len(first), len(second)] == [201, 101]
    allocation = read_json(keys / "sample.json")["coder_b_subset"]
    overflow = minority_size > 101
    assert allocation["priority_overflow"] == overflow
    assert allocation["predicted_minority_sides"] == ["B"]
    subset = allocation["strata"]
    assert Counter(item["stratum"] for item in second) == Counter({name: info["drawn"] for name, info in subset.items()})
    assert subset[strata[2]]["inclusion_probability"] == min(1, 101 / minority_size)
    assert subset[strata[0]]["inclusion_probability"] == subset[strata[1]]["inclusion_probability"] == (
        max(0, 101 - minority_size) / (201 - minority_size))
    build_outboxes(paths, paths)
    for person in names.values():
        outbox = paths.derived / "outbox" / person.lower()
        assert "Wednesday 16 December" in (outbox / f"README_{person.upper()}.txt").read_text(encoding="utf-8")
        template = sheets / sheet_name(person, "heldout", TOPIC)
        assert template.read_bytes() == (outbox / template.name).read_bytes()
        with template.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            assert reader.fieldnames == ["display_id", "text", "label"]
            assert all(item["label"] == "" and item["text"] == "Invented evidence" for item in reader)

    def label_a(row):
        return LABELS[int(row["user"]) % len(LABELS)]

    def label_b(row):
        user = int(row["user"])
        return LABELS[(user + (user % 7 == 0)) % len(LABELS)]

    for coder, label in zip(CODERS, (label_a, label_b), strict=True):
        complete(paths, "heldout", TOPIC, coder, label)
    returned = inbox(paths, names[CODERS[1]]) / sheet_name(names[CODERS[1]], "heldout", TOPIC)
    with returned.open(encoding="utf-8-sig", newline="") as stream:
        completed = list(csv.DictReader(stream))
    outsider = next(row for row in first if row["user"] not in second_order)
    write_csv(returned, SHEET_FIELDS, [completed[0] | {"display_id": outsider["display_id"]}, *completed[1:]])
    with pytest.raises(ValueError, match="one valid label for every display ID"):
        evaluate_sheets(paths, TOPIC, "heldout", settings)
    assert not (keys / "pre_adjudication.csv").exists()
    write_csv(returned, SHEET_FIELDS, completed)

    report = evaluate_sheets(paths, TOPIC, "heldout", settings)
    agree = report["agreement"]
    assert agree["primary"] == "inverse_probability_weighted"
    assert agree["descriptive"] == "unweighted"
    assert ", weighted kappa=" in capsys.readouterr().out
    assert report.get("coder_b_zero_probability_strata", []) == (sorted(strata[:2]) if overflow else [])
    assert agree["unweighted"]["sample_size"] == 101
    assert agree["unweighted"]["raw_agreement"]["numerator"] == sum(label_a(row) == label_b(row) for row in second)
    assert agree["unweighted"]["cohens_kappa"]["bootstrap_95"] is not None
    assert agree["inverse_probability_weighted"]["cohens_kappa"]["bootstrap_95"] is not None
    for coder, sample, label in zip(CODERS, (first, second), (label_a, label_b), strict=True):
        weighted = report["classifier"][coder]["inverse_probability_weighted"]
        assert weighted["sample_size"] == len(sample)
        predicted_b = [row for row in sample if row["side"] == "B"]
        reference_b = [row for row in sample if label(row) == "B"]

        def weight(row):
            probability = first_prob[row["stratum"]]
            if coder == CODERS[1]:
                probability *= subset[row["stratum"]]["inclusion_probability"]
            return 1 / probability

        hits = sum(weight(row) for row in predicted_b if label(row) == "B")
        for measure, denominator in (("precision", predicted_b), ("recall", reference_b)):
            rate = weighted["by_side"]["B"][measure]
            assert rate["numerator"] == pytest.approx(hits)
            assert rate["denominator"] == pytest.approx(sum(map(weight, denominator)))
    with (keys / "pre_adjudication.csv").open(encoding="utf-8-sig", newline="") as stream:
        assert sum(not row[CODERS[1]] for row in csv.DictReader(stream)) == 100
    returned.write_text("An edited return", encoding="utf-8")
    assert evaluate_sheets(paths, TOPIC, "heldout", settings) == report


def test_two_phase_weights_reproduce_planted_population():
    # Labels are constant within each stratum and all quotas here are integral.
    design = [
        ("unclear:B:activity_1", 36, 2, "B", "B"),
        ("outside:B:activity_2", 4, 4, "B", "A"),
        ("outside:A:activity_1", 40, 2, "A", "A"),
        ("unclear:A:activity_2", 40, 4, "mixed", "neutral"),
        ("outside:insufficient:activity_1", 40, 1, "neutral", "mixed"),
        ("unclear:insufficient:activity_2", 40, 2, "insufficient", "insufficient"),
    ]
    rows, labels, population = [], [], []
    for stratum, n, expansion, a, b in design:
        side = stratum.split(":")[1]
        rows.extend([{"stratum": stratum, "side": side, "inclusion_probability": 1 / expansion}] * n)
        labels.extend([(a, b)] * n)
        population.extend([(a, b, side)] * (n * expansion))
    priority = {row["stratum"] for row in rows if row["side"] == "B"}
    selected, subset = stratified_subset(rows, "stratum", .5, 7, priority_strata=priority)
    paired = set(selected)
    pairs = [(a, b if i in paired else None) for i, (a, b) in enumerate(labels)]
    report = heldout_report(TOPIC, rows, pairs, replace(Settings.load(), bootstrap_draws=50), subset)

    pop_a, pop_b, predicted = zip(*population, strict=True)
    agreement = report["agreement"]
    weighted = agreement[agreement["primary"]]
    expected = evaluate_labels(pop_a, pop_b, draws=50)
    np.testing.assert_allclose(weighted["confusion_matrix"], expected["confusion_matrix"])
    assert weighted["cohens_kappa"]["estimate"] == pytest.approx(expected["cohens_kappa"]["estimate"])
    assert agreement["unweighted"]["cohens_kappa"]["estimate"] != pytest.approx(expected["cohens_kappa"]["estimate"])
    precision = report["classifier"][CODERS[1]]["inverse_probability_weighted"]["by_side"]["B"]["precision"]
    expected_precision = evaluate_labels(pop_b, predicted, draws=50)["by_side"]["B"]["precision"]
    assert precision["numerator"] == expected_precision["numerator"] == 72
    assert precision["denominator"] == expected_precision["denominator"] == 88
    assert precision["estimate"] == pytest.approx(expected_precision["estimate"])
