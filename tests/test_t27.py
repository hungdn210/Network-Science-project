import csv
from io import StringIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from wtad.cli import main
from wtad.coding_roster import CODERS, inbox, load_roster, private_path, return_path, sheet_name
from wtad.config import PROJECT_ROOT, DataPaths
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.pass2_sheets import STRATA, write_csv
from wtad.pass2_text import TOPICS
from wtad.stance_eval import gate_g2, gate_input
from wtad.stance_sheets import SHEET_FIELDS, completed_labels, directories, publish_sample, sample_keys
from wtad.submission import RESULT_STEMS, SOURCE_RULES
from wtad.submission_private import RELATIVE_FILES

TOPIC = TOPICS[0]
EVIDENCE = "Issued evidence, with accents and punctuation: café; line one\r\nline two."
PAIRS = (("A", "B"), ("B", "mixed"), ("neutral", "insufficient"), ("mixed", "mixed"), ("A", "A"))


@pytest.fixture
def roots(tmp_path, monkeypatch):
    source, paths = DataPaths(tmp_path / "archive"), DataPaths(tmp_path / "coding")
    monkeypatch.setenv("WTAD_DATA_ROOT", str(source.root))
    monkeypatch.setenv("WTAD_CODING_ROOT", str(paths.root))
    return source, paths


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _issue(paths, stage="pilot", topic=TOPIC, **summary):
    sheets, keys = directories(paths, stage, topic)
    keys.mkdir(parents=True)
    roster = load_roster()
    names = roster["dev_training" if stage == "dev" else stage]
    shift = len(PAIRS) if stage == "dev" else 0
    publish_sample(paths, topic, stage, "fixture", [
        {"user": i + shift, "evidence_ids": [i + shift], "stratum": "other", "inclusion_probability": 1.0,
         "text": f"{i + shift} {EVIDENCE}"} for i in range(len(PAIRS))], summary, names, 42)
    return sheets, keys


def _fixture_rows(paths, sheets, person, stage, topic, role):
    issued = _read(sheets / sheet_name(person, stage, topic))
    users = {row["display_id"]: int(row["user"]) for row in sample_keys(paths, stage, topic, role)}
    return [row | {"label": PAIRS[users[row["display_id"]] % len(PAIRS)][CODERS.index(role)]} for row in issued]


def _csv(path, header, rows, *, encoding="utf-8", delimiter=","):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = StringIO(newline="")
    writer = csv.writer(stream, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    path.write_bytes(stream.getvalue().encode(encoding))


def _intake(person, stage="pilot", topic=TOPIC):
    return main(["intake", "--person", person, "--stage", stage, "--topic", topic])


@pytest.mark.parametrize(("extension", "codec", "separator", "encoding", "delimiter"), [
    (".CSV", "cp1252", ";", "cp1252", "semicolon"),
    (".tsv", "utf-16", "\t", "utf-16", "tab"),
    (".txt", "utf-8-sig", "\t", "utf-8-sig", "tab"),
])
def test_delimited_intake_restores_template_and_is_idempotent(roots, capsys, extension, codec, separator, encoding,
                                                             delimiter):
    _, paths = roots
    sheets, _ = _issue(paths)
    rows = _fixture_rows(paths, sheets, "Nicola", "pilot", TOPIC, CODERS[0])
    folder = inbox(paths, "Nicola")
    raw = folder / "download" / f"Copy of PILOT {TOPIC.replace('_', ' ').upper()}.completed (1){extension}"
    _csv(raw, (" Label ", " TEXT ", " Display_ID "), [(f" ' {row['label'].lower()} ' ", "Révisé;\r\nedited",
                                                      row["display_id"]) for row in reversed(rows)],
         encoding=codec, delimiter=separator)
    original = raw.read_bytes()
    assert _intake(" nICOLA ") == 0
    output = capsys.readouterr().out
    assert f"rows=5 encoding={encoding} delimiter={delimiter}" in output
    assert "unresolved=0 text-changed=5" in output
    assert "Révisé" not in output and all(row["display_id"] not in output for row in rows)
    canonical = return_path(paths, "Nicola", "pilot", TOPIC)
    assert canonical.name.endswith(".completed.csv") and _read(canonical) == rows
    assert canonical.read_bytes().startswith(b"display_id,text,label\r\n")
    archived, = folder.glob("_raw/*/*")
    assert archived.name == raw.name and archived.read_bytes() == original and not raw.exists()
    stamp = canonical.stat().st_mtime_ns
    assert _intake("Nicola") == 0
    assert "already canonical" in capsys.readouterr().out
    assert canonical.stat().st_mtime_ns == stamp and list(folder.glob("_raw/*/*")) == [archived]


def test_problem_report_has_only_ids_reasons_and_raw_labels(roots, capsys):
    _, paths = roots
    sheets, _ = _issue(paths)
    rows = _fixture_rows(paths, sheets, "Nicola", "pilot", TOPIC, CODERS[0])
    ids = [row["display_id"] for row in rows]
    folder = inbox(paths, "Nicola")
    raw = folder / f"Pilot {TOPIC} (1).csv"
    table = [(ids[0], "Edited evidence", "neut"), (ids[1], "Edited evidence", ""),
             (ids[2], "Edited evidence", "?"), (ids[2], "Edited evidence", "A/B"),
             (ids[3], "Edited evidence", "mixed"), ("extra", "Edited evidence", "A")]
    _csv(raw, SHEET_FIELDS, table)
    original = raw.read_bytes()
    assert _intake("Nicola") == 1
    out = capsys.readouterr().out
    assert all(part in out for part in ("blank_label=1", "duplicate_id=1", "missing_id=1", "extra_id=1",
                                        "unknown_label=3", "unresolved=7"))
    assert all(value not in out for value in (*ids, "neut ", "Edited evidence"))
    diagnostics, = folder.glob("*.problems.csv")
    assert {(row["display_id"], row["problem_type"], row["raw_label"]) for row in _read(diagnostics)} == {
        (ids[0], "unknown_label", "neut"), (ids[1], "blank_label", ""), (ids[2], "unknown_label", "?"),
        (ids[2], "duplicate_id", "A/B"), (ids[2], "unknown_label", "A/B"), ("extra", "extra_id", "A"),
        (ids[4], "missing_id", ""),
    }
    assert raw.read_bytes() == original and not (folder / "_raw").exists()
    assert return_path(paths, "Nicola", "pilot", TOPIC, required=False) is None
    previous = diagnostics.read_bytes()
    _csv(raw, SHEET_FIELDS, ([row[field] for field in SHEET_FIELDS] for row in rows))
    assert _intake("Nicola") == 0
    assert not diagnostics.exists()
    assert next(folder.glob("_raw/*/*.problems.csv")).read_bytes() == previous
    assert _read(return_path(paths, "Nicola", "pilot", TOPIC)) == rows


@pytest.mark.parametrize(("header", "problem"), [("Display ID", "missing_header:label"),
                                                   ("label;label;display_id", "duplicate_header:label")])
def test_required_headers(roots, capsys, header, problem):
    _, paths = roots
    _issue(paths)
    folder = inbox(paths, "Nicola")
    raw = folder / f"pilot {TOPIC}.csv"
    raw.parent.mkdir(parents=True)
    raw.write_text(header + "\n", encoding="utf-8")
    assert _intake("Nicola") == 1
    assert f"{problem}=1" in capsys.readouterr().out


@pytest.mark.parametrize("legacy", [False, True])
def test_ambiguity_lists_names_and_leaves_both_candidates(roots, capsys, legacy):
    _, paths = roots
    sheets, _ = _issue(paths)
    folder = inbox(paths, "Nicola")
    candidates = (folder / f"pilot {TOPIC} (1).csv",
                  sheets / "harry.completed.csv" if legacy else folder / f"PILOT {TOPIC} (2).xlsx")
    for path in candidates:
        _csv(path, SHEET_FIELDS, [])
    with pytest.raises(SystemExit) as stopped:
        _intake("Nicola")
    assert stopped.value.code == 1
    message = capsys.readouterr().err
    assert "Multiple coding returns" in message and all(path.name in message for path in candidates)
    assert all(path.is_file() for path in candidates) and not (folder / "_raw").exists()


def test_write_failure_restores_raw_before_retry(roots, monkeypatch, capsys):
    _, paths = roots
    sheets, _ = _issue(paths)
    rows = _fixture_rows(paths, sheets, "Nicola", "pilot", TOPIC, CODERS[0])
    folder = inbox(paths, "Nicola")
    raw = folder / f"Pilot {TOPIC} (1).csv"
    _csv(raw, SHEET_FIELDS, ([row[field] for field in SHEET_FIELDS] for row in rows))
    content = raw.read_bytes()
    rename = Path.rename

    def unavailable(path, target):
        if path.name == "output.tmp":
            raise PermissionError("Fixture output is unavailable")
        return rename(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", unavailable)
        with pytest.raises(SystemExit) as stopped:
            _intake("Nicola")
    assert stopped.value.code == 1 and "Fixture output is unavailable" in capsys.readouterr().err
    assert raw.read_bytes() == content and return_path(paths, "Nicola", "pilot", TOPIC, required=False) is None
    assert _intake("Nicola") == 0
    assert _read(return_path(paths, "Nicola", "pilot", TOPIC)) == rows


def test_invalid_xlsx_requests_csv_without_printing_contents(roots, capsys):
    _, paths = roots
    _issue(paths)
    folder = inbox(paths, "Nicola")
    raw = folder / f"Pilot {TOPIC}.xlsx"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"fixture contents")
    assert _intake("Nicola") == 1
    out = capsys.readouterr().out
    assert "Unreadable XLSX first worksheet. Request a CSV UTF-8 export." in out and "fixture contents" not in out
    diagnostics, = folder.glob("*.problems.csv")
    assert _read(diagnostics) == [{"display_id": "", "problem_type": "unreadable_xlsx", "raw_label": ""}]
    assert raw.is_file()


def _xlsx(path, rows):
    worksheet = ET.Element("worksheet", xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main")
    data = ET.SubElement(worksheet, "sheetData")
    header = ET.SubElement(data, "row")
    ET.SubElement(ET.SubElement(header, "c", r="A1", t="s"), "v").text = "0"
    ET.SubElement(ET.SubElement(header, "c", r="C1", t="s"), "v").text = "1"
    for number, original in enumerate(rows, 2):
        row = ET.SubElement(data, "row")
        for column, text in (("A", original["display_id"]), ("C", f" {original['label'].lower()} ")):
            cell = ET.SubElement(row, "c", r=f"{column}{number}", t="inlineStr")
            ET.SubElement(ET.SubElement(cell, "is"), "t").text = text
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w") as package:
        package.writestr("xl/workbook.xml", """<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>
            <sheet name="Return" sheetId="2" r:id="rId9"/><sheet name="Other" sheetId="1" r:id="rId1"/>
            </sheets></workbook>""")
        package.writestr("xl/_rels/workbook.xml.rels", """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
            <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
            <Relationship Id="rId9" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="/xl/worksheets/sheet2.xml"/>
            <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
            </Relationships>""")
        package.writestr("xl/sharedStrings.xml", "<sst><si><t>display_id</t></si><si><r><t>La</t></r><r><t>bel</t></r></si></sst>")
        package.writestr("xl/worksheets/sheet2.xml", ET.tostring(worksheet))
        package.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")


@pytest.mark.parametrize("stage", ["pilot", "dev_reliability"])
def test_intake_through_strict_reader_and_private_review(roots, capsys, stage):
    _, paths = roots
    sheets, keys = _issue(paths, stage)
    if stage == "dev_reliability":
        _issue(paths, "dev", reliability_sample_sha256=file_sha256(keys / "sample.json"))
    roster = load_roster()
    for role, person in roster[stage].items():
        rows = _fixture_rows(paths, sheets, person, stage, TOPIC, role)
        folder = inbox(paths, person)
        _xlsx(folder / f"Copy of {stage} {TOPIC} (1).xlsx", rows)
        assert _intake(person, stage) == 0
        assert "encoding=xlsx delimiter=n/a" in capsys.readouterr().out
        labels = completed_labels(paths, stage, TOPIC, role, sample_keys(paths, stage, TOPIC, role), roster)
        assert labels == {row["display_id"]: row["label"] for row in rows}
    command = ["stance-eval", "--stage", "dev" if stage == "dev_reliability" else stage, "--topic", TOPIC]
    assert main(command) == 0
    console = capsys.readouterr().out
    assert "5 paired labels, 3 disagreements, kappa" in console and EVIDENCE not in console
    assert "evaluation.json" not in console and "s_" not in console.replace(TOPIC, "")
    review = keys / "disagreements.csv"
    rows = _read(review)
    assert tuple(rows[0]) == ("display_id", "text", "label_Nicola", "label_Claudio", "disagreement_type", "harry_note")
    keys_a = {int(row["user"]): row["display_id"] for row in sample_keys(paths, stage, TOPIC, CODERS[0])}
    assert [(row["display_id"], row["text"], row["label_Nicola"], row["label_Claudio"], row["disagreement_type"],
             row["harry_note"]) for row in rows] == [
        (keys_a[0], f"0 {EVIDENCE}", "A", "B", "side vs side", ""),
        (keys_a[1], f"1 {EVIDENCE}", "B", "mixed", "side vs non-side", ""),
        (keys_a[2], f"2 {EVIDENCE}", "neutral", "insufficient", "within non-side", ""),
    ]
    evaluation = read_json(keys / "evaluation.json")
    agreement = evaluation["agreement"]
    assert agreement["unweighted"]["confusion_matrix"] == [
        [1, 1, 0, 0, 0], [0, 0, 1, 0, 0], [0, 0, 1, 0, 0], [0, 0, 0, 0, 1], [0, 0, 0, 0, 0]]
    assert agreement["collapsed"]["unweighted"]["confusion_matrix"] == [[1, 1, 0], [0, 0, 1], [0, 0, 2]]
    assert not RELATIVE_FILES.fullmatch(f"annotations/stance_keys/{stage}/{TOPIC}/disagreements.csv")
    assert not RESULT_STEMS.fullmatch(review.stem) and all(".csv" not in suffixes for suffixes in SOURCE_RULES.values())
    if stage == "dev_reliability":
        reliability = gate_input(evaluation, None)
        assert "disagreements" not in reliability
        with pytest.raises(ValueError, match="unexpected fields: disagreements"):
            gate_g2(reliability | {"disagreements": rows}, {})
    with pytest.raises(ValueError, match="private storage"):
        private_path(PROJECT_ROOT / "results/disagreements.csv")
    rows[0]["harry_note"] = "Clarify the codebook."
    write_csv(review, tuple(rows[0]), rows)
    assert main(command) == 0 and _read(review) == rows


def test_topicality_yes_no_and_unfiltered_intake(roots, capsys):
    source, paths = roots
    folder = inbox(paths, "Nicola")
    topic = TOPICS[1]
    person = "Nicola"
    name = sheet_name(person, "topicality", topic)
    fields = ("display_id", "text", "topical_yes_no")
    issued = [{"display_id": f"fixture-{i}", "text": EVIDENCE, "topical_yes_no": ""} for i in range(2)]
    templates = source.derived / "coding_sheets"
    templates.mkdir(parents=True)
    write_csv(templates / name, fields, issued)
    pass2 = source.derived / "pass2"
    pass2.mkdir()
    write_json(pass2 / "pass2_manifest.json", {"coding_sheets": {topic: {
        "total_draws": 2, "population_by_stratum": dict(zip(STRATA, (2, 0, 0, 0), strict=True)),
        "random_draws": 2, "enriched_draws": {},
    }}})
    keys = source.derived / "coding_keys"
    keys.mkdir()
    write_csv(keys / f"topicality_{topic}_key.csv", ("display_id", "stratum", "inclusion_probability"), [
        {"display_id": row["display_id"], "stratum": STRATA[0], "inclusion_probability": 1} for row in issued])
    _csv(folder / f"Topicality {topic} completed (1).csv", fields,
         [(issued[1]["display_id"], "changed", " No "), (issued[0]["display_id"], "changed", "'YES'")])
    for stage in ("dev", "dev_reliability"):
        sheets, _ = _issue(paths, stage, topic)
        rows = _fixture_rows(paths, sheets, person, stage, topic, CODERS[0])
        _csv(folder / f"{stage.replace('_', ' ')} {topic}.csv", SHEET_FIELDS,
             ([row[field] for field in SHEET_FIELDS] for row in rows))
    assert main(["intake", "--person", person]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 3
    canonical = return_path(paths, person, "topicality", topic)
    assert _read(canonical) == [row | {"topical_yes_no": label} for row, label in zip(issued, ("yes", "no"), strict=True)]
    assert main(["topicality-eval", "--topic", topic]) == 0
    evaluation = paths.derived / "coding_returns" / f"topicality_{topic}_evaluation.json"
    assert read_json(evaluation)["dictionary"]["strict"]["precision"] == .5
