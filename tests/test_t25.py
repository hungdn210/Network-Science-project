from shutil import copyfile

import pytest

from wtad import coding_outboxes, stance_workflow
from wtad.cli import main
from wtad.coding_roster import CODERS, LEGACY, inbox, load_roster, sheet_name
from wtad.config import PROJECT_ROOT, DataPaths
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.pass2_sheets import STRATA, write_csv
from wtad.pass2_tables import LAYERS
from wtad.pass2_text import TOPICS
from wtad.stance_sheets import SHEET_FIELDS, Settings, directories, publish_sample, sample_keys
from wtad.stance_synthetic import complete, make_outputs
from wtad.topicality import evaluate_topic


def test_default_coder_roster():
    paired = {CODERS[0]: "Nicola", CODERS[1]: "Claudio"}
    assert load_roster() == dict.fromkeys(("pilot", "dev_reliability", "heldout", "rq2"), paired) | {
        "dev_training": {CODERS[0]: "Nicola"},
        "topicality": {CODERS[0]: "Nicola"},
        "hand_traces": {CODERS[0]: "Harry"},
    }


@pytest.fixture
def roster_file(tmp_path):
    path = tmp_path / "project/config/coders.toml"
    path.parent.mkdir(parents=True)
    copyfile(PROJECT_ROOT / "config/coders.toml", path)
    return path


def _switch(path, stage, old, new):
    before, body = path.read_text(encoding="utf-8").split(f"[{stage}]\n", 1)
    head, separator, tail = body.partition("\n\n")
    path.write_text(before + f"[{stage}]\n" + head.replace(old, new, 1) + separator + tail, encoding="utf-8")


@pytest.mark.parametrize("stage", ["pilot", "dev_reliability", "heldout", "rq2"])
def test_reliability_roles_refuse_the_same_person(roster_file, stage):
    _switch(roster_file, stage, 'coder_B = "Claudio"', 'coder_B = "nicola"')
    with pytest.raises(ValueError, match=f"{stage} requires different people"):
        load_roster(roster_file.parents[1])


def test_roster_requires_a_hand_trace_reviewer(roster_file):
    before, _, _ = roster_file.read_text(encoding="utf-8").partition("[hand_traces]")
    roster_file.write_text(before, encoding="utf-8")
    with pytest.raises(ValueError, match="must define every coding stage"):
        load_roster(roster_file.parents[1])


def test_legacy_returns_and_keys_are_resolved_by_role(tmp_path):
    paths = DataPaths(tmp_path)
    topic = TOPICS[0]
    _, keys = directories(paths, "pilot", topic)
    keys.mkdir(parents=True)
    names = load_roster()["pilot"]
    rows = [{"user": i, "evidence_ids": [i], "text": "Invented feedback.", "stratum": "other",
             "inclusion_probability": 1.0} for i in range(8)]
    publish_sample(paths, topic, "pilot", "fixture", rows, {}, names, 7)
    manifest = read_json(keys / "sample.json")
    manifest.pop("coder_names")
    write_json(keys / "sample.json", manifest)
    for role, person in names.items():
        (keys / f"{role}_key.csv").rename(keys / f"{LEGACY[role]}_key.csv")
        folder = inbox(paths, person) / "pilot" / topic
        folder.mkdir(parents=True)
        write_csv(folder / f"{LEGACY[role]}.csv", SHEET_FIELDS, [
            {"display_id": row["display_id"], "text": "", "label": "A" if role == CODERS[0] else "B"}
            for row in sample_keys(paths, "pilot", topic, role)])
    with pytest.warns(UserWarning, match="Legacy return") as recorded:
        result = stance_workflow.evaluate_sheets(paths, topic, "pilot", Settings.load())
    assert len(recorded) == 2
    assert any("harry.csv" in str(warning.message) and "coder_A (Nicola)" in str(warning.message)
               for warning in recorded)
    assert any("teammate.csv" in str(warning.message) and "coder_B (Claudio)" in str(warning.message)
               for warning in recorded)
    assert result["agreement"]["unweighted"]["confusion_matrix"][0][1] == len(rows)
    assert result["agreement"]["reference"] == CODERS[0]
    assert result["agreement"]["second"] == CODERS[1]
    assert read_json(keys / "evaluation_receipt.json")["coder_names"] == names
    aggregate = (keys / "evaluation.json").read_text(encoding="utf-8")
    assert all(person not in aggregate for person in names.values())


def test_initial_outboxes_archive_legacy_templates_and_follow_a_roster_switch(tmp_path, monkeypatch, roster_file):
    source, paths = DataPaths(tmp_path / "archive"), DataPaths(tmp_path / "coding")
    make_outputs(source)
    monkeypatch.setenv("WTAD_DATA_ROOT", str(source.root))
    monkeypatch.setenv("WTAD_CODING_ROOT", str(paths.root))
    roster = load_roster()
    digest = file_sha256(source.derived / "pass2/pass2_manifest.json")
    legacy = {}
    for stage in ("pilot", "dev_reliability", "dev"):
        for topic in TOPICS:
            sheets, keys = directories(paths, stage, topic)
            sheets.mkdir(parents=True)
            keys.mkdir(parents=True)
            write_json(keys / "sample.json", {"pass2_manifest_sha256": digest, "rows": 0})
            for role in (CODERS[:1] if stage == "dev" else CODERS):
                template = sheets / f"{LEGACY[role]}.csv"
                write_csv(template, SHEET_FIELDS, [])
                legacy[template] = template.read_bytes()
                write_csv(keys / f"{LEGACY[role]}_key.csv", ("display_id", "user"), [])
    topicality = source.derived / "coding_sheets"
    topicality.mkdir()
    topicality_keys = source.derived / "coding_keys"
    topicality_keys.mkdir()
    manifest_path = source.derived / "pass2/pass2_manifest.json"
    manifest = read_json(manifest_path)
    manifest["coding_sheets"] = {}
    for topic in TOPICS:
        write_csv(topicality / f"topicality_{topic}.csv", ("display_id", "text", "topical_yes_no"), [
            {"display_id": "fixture", "text": "Invented example.", "topical_yes_no": ""}])
        write_csv(topicality_keys / f"topicality_{topic}_key.csv",
                  ("display_id", "stratum", "inclusion_probability"),
                  [{"display_id": "fixture", "stratum": "strict", "inclusion_probability": 1.0}])
        manifest["coding_sheets"][topic] = {"total_draws": 1, "random_draws": 0,
                                             "population_by_stratum": dict.fromkeys(STRATA, 0) | {"strict": 1},
                                             "enriched_draws": {"strict": 1}}
        for layer in LAYERS:
            write_csv(topicality / f"hand_trace_{topic}_{layer}.csv", ("sample",), [{"sample": "fixture"}])
    write_csv(topicality / "repost_text_mismatches.csv", ("sample",), [{"sample": "fixture"}])
    write_json(manifest_path, manifest)

    assert main(["stance-sheets", "--stage", "pilot"]) == 0
    assert main(["stance-sheets", "--stage", "dev"]) == 0
    assert main(["coding-outboxes", "--require-initial"]) == 0
    for template, content in legacy.items():
        assert not template.exists()
        archived, = (template.parent / "_superseded").glob(f"*/{template.name}")
        assert archived.read_bytes() == content
    outbox = paths.derived / "outbox"
    assert {name: len(list((outbox / name).glob("*.csv"))) for name in ("claudio", "nicola", "harry")} == {
        "claudio": 4, "nicola": 8, "harry": 7}
    assert not list(outbox.rglob("*_key.csv"))
    assert {p.name for p in (outbox / "harry").glob("*.csv")} == {
        p.name for p in topicality.glob("hand_trace_*.csv")} | {"repost_text_mismatches.csv"}
    for topic in TOPICS:
        assert (outbox / "nicola" / sheet_name("Nicola", "topicality", topic)).read_bytes() == (
            topicality / f"topicality_{topic}.csv").read_bytes()
    for person in ("Claudio", "Nicola", "Harry"):
        assert inbox(paths, person).is_dir()
        readme = (outbox / person.lower() / f"README_{person.upper()}.txt").read_text(encoding="utf-8")
        assert 5 <= len(readme.splitlines()) <= 10
        assert ("Send the completed CSVs back to Harry through the private channel he used. "
                f"Harry files them in derived/inbox/{person.lower()}/.") in readme
        assert "code independently" in readme.lower() and "after submitting" in readme
        assert ("by Saturday 12 December" in readme) == (person == "Nicola")
        assert (outbox / person.lower() / "TEAM_GUIDE_NICOLA_CLAUDIO.md").is_file() == (person != "Harry")
    for person in ("claudio", "nicola"):
        folder = outbox / person
        assert (folder / "TEAM_GUIDE_NICOLA_CLAUDIO.md").read_bytes() == (
            PROJECT_ROOT / "docs/TEAM_GUIDE_NICOLA_CLAUDIO.md").read_bytes()
        assert (folder / "codebook_v0.md").read_bytes() == (PROJECT_ROOT / "docs/codebook_v0.md").read_bytes()
        readme = (folder / f"README_{person.upper()}.txt").read_text(encoding="utf-8")
        assert "Friday 4 December at 20:00" in readme and "Sunday 6 December at 22:00" in readme
        assert ("development training" in readme) == (person == "nicola")
        for topic in TOPICS:
            assert (folder / sheet_name(person, "dev", topic)).is_file() == (person == "nicola")

    topic = TOPICS[0]
    issued = {}
    for stage in ("pilot", "dev_reliability", "dev"):
        for candidate in TOPICS:
            sheets, keys = directories(paths, stage, candidate)
            for template in sheets.glob("*__fill_column_label.csv"):
                folder = outbox / template.name.split("__", 1)[0].lower()
                copy = folder / template.name
                assert template.read_bytes() == copy.read_bytes()
                issued.update({template: template.read_bytes(), copy: copy.read_bytes()})
            issued.update({key: key.read_bytes() for key in (*keys.glob("*_key.csv"), keys / "sample.json")})
    complete(paths, "dev", topic, CODERS[0], lambda _: "A")
    return_file = inbox(paths, "Nicola") / sheet_name("Nicola", "dev", topic)
    issued[return_file] = return_file.read_bytes()
    # Force a handoff refresh while keeping both the returned and unreturned source sheets.
    old_readme = outbox / "nicola" / "README_NICOLA.txt"
    old_readme.write_text("Earlier handoff", encoding="utf-8")
    assert main(["coding-outboxes", "--require-initial"]) == 0
    assert all(path.read_bytes() == content for path, content in issued.items())
    archived, = outbox.glob("_superseded/*/nicola/README_NICOLA.txt")
    assert archived.read_text(encoding="utf-8") == "Earlier handoff"

    a, b = [[tuple(row["evidence_ids"] for row in sample_keys(paths, stage, topic, role))
             for stage in ("pilot", "dev_reliability")] for role in CODERS]
    assert all(set(first) == set(second) and first != second for first, second in zip(a, b, strict=True))
    key_a, key_b = (sample_keys(paths, "pilot", topic, role) for role in CODERS)
    assert {row["display_id"] for row in key_a}.isdisjoint(row["display_id"] for row in key_b)

    _switch(roster_file, "pilot", 'coder_A = "Nicola"', 'coder_A = "Riley"')
    switched = load_roster(roster_file.parents[1])
    assert switched["dev_reliability"] == roster["dev_reliability"]
    monkeypatch.setattr(stance_workflow, "load_roster", lambda: switched)
    monkeypatch.setattr(coding_outboxes, "load_roster", lambda project: switched)
    assert main(["stance-sheets", "--stage", "pilot"]) == 0
    assert main(["coding-outboxes", "--require-initial"]) == 0
    assert (outbox / "riley" / sheet_name("Riley", "pilot", topic)).is_file()
    assert not (outbox / "nicola" / sheet_name("Nicola", "pilot", topic)).exists()
    assert tuple(row["evidence_ids"] for row in sample_keys(paths, "pilot", topic, CODERS[0])) == a[0]
    for role in CODERS:
        complete(paths, "pilot", topic, role, lambda _: "A", roster=switched)
    assert main(["stance-eval", "--stage", "pilot", "--topic", topic]) == 0
    _, keys = directories(paths, "pilot", topic)
    assert read_json(keys / "evaluation_receipt.json")["coder_names"] == switched["pilot"]
    with pytest.raises(ValueError, match="roster differs"):
        stance_workflow.evaluate_sheets(paths, topic, "pilot", Settings.load(), roster=roster)

    topicality_return = inbox(paths, "Nicola") / sheet_name("Nicola", "topicality", topic)
    write_csv(topicality_return, ("display_id", "text", "topical_yes_no"),
              [{"display_id": "fixture", "text": "", "topical_yes_no": "yes"}])
    report = evaluate_topic(paths, topic, source=source)
    assert report["coder_role"] == CODERS[0] and report["dictionary"]["strict"]["precision"] == 1
    assert read_json(paths.derived / f"coding_returns/topicality_{topic}_receipt.json")["coder_names"] == {
        CODERS[0]: "Nicola"}
