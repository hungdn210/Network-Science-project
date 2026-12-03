import csv

import pytest

from wtad.cli import main
from wtad.coding_roster import CODERS, load_roster, sheet_name
from wtad.config import DataPaths
from wtad.g2_feasibility import feasible_topology, projected_width
from wtad.pass1_state import file_sha256, write_json
from wtad.pass2_sheets import check_topicality_templates, write_csv
from wtad.pass2_text import TOPICS
from wtad.stance_sheets import SHEET_FIELDS, directories, sample_keys
from wtad.stance_synthetic import make_outputs


def test_dev_uses_read_only_inputs_and_publishes_independent_blind_copies(tmp_path, monkeypatch):
    source, output = (DataPaths(tmp_path / name) for name in ("archive", "coding"))
    make_outputs(source)
    digest = file_sha256(source.derived / "pass2/pass2_manifest.json")
    monkeypatch.setenv("WTAD_DATA_ROOT", str(source.root))
    monkeypatch.setenv("WTAD_CODING_ROOT", str(output.root))
    for topic in TOPICS:
        _, pilot = directories(output, "pilot", topic)
        pilot.mkdir(parents=True)
        write_json(pilot / "sample.json", {"pass2_manifest_sha256": digest, "rows": 0})
        write_csv(pilot / "harry_key.csv", ("display_id", "user"), [])

    assert main(["stance-sheets", "--stage", "dev"]) == 0
    assert not (source.derived / "stance_sheets").exists()
    for topic in TOPICS:
        a, b = [sample_keys(output, "dev_reliability", topic, coder, digest) for coder in CODERS]
        assert len(a) == len(b) == 60
        assert {row["user"] for row in a} == {row["user"] for row in b}
        assert {row["display_id"] for row in a}.isdisjoint(row["display_id"] for row in b)
        remainder = sample_keys(output, "dev", topic, CODERS[0], digest)
        assert len(remainder) == 40
        assert {row["user"] for row in a}.isdisjoint(row["user"] for row in remainder)
        sheets, _ = directories(output, "dev_reliability", topic)
        for person in load_roster()["dev_reliability"].values():
            filename = sheet_name(person, "dev_reliability", topic)
            with (sheets / filename).open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                assert tuple(reader.fieldnames) == SHEET_FIELDS
                assert not any(row["label"] for row in reader)


def test_g2_topology_counts_distinct_matched_posts_and_handles_an_empty_layer():
    events = [{"actor": a, "target_author": b, "layer": layer, "target_post_id": post}
              for a, b, layer, post in ((1, 2, "reply", 9), (1, 2, "reply", 9), (1, 2, "repost", 9),
                                        (2, 3, "quote", 8), (1, 3, "quote", 8), (4, 2, "reply", 10))]
    accounts, edges, matched = feasible_topology(events, {1, 2, 3, 4})
    assert accounts == {1, 2}
    assert (len(edges["reply"]), len(edges["quote"]), matched) == (2, 0, 1)
    accounts, edges, matched = feasible_topology(events[:2], {1, 2, 3, 4})
    assert matched == 0
    assert projected_width(edges, accounts, 0, None) == (None, 0)


def test_pass2_template_preflight_preserves_an_existing_return(tmp_path):
    path = tmp_path / "topicality_synthetic.csv"
    fields = ("display_id", "text", "topical_yes_no")
    write_csv(path, fields, [{"display_id": "invented", "text": "Synthetic example.", "topical_yes_no": ""}])
    check_topicality_templates(tmp_path)
    write_csv(path, fields, [{"display_id": "invented", "text": "Synthetic example.", "topical_yes_no": "yes"}])
    original = path.read_bytes()
    with pytest.raises(ValueError, match="Archive the existing topicality return and its matching key"):
        check_topicality_templates(tmp_path)
    assert path.read_bytes() == original
