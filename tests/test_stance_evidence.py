import csv
from dataclasses import replace
import json
import subprocess
import sys

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from wtad import stance_model, stance_workflow
from wtad.cli import main
from wtad.coding_roster import CODERS, load_roster, sheet_name
from wtad.config import DataPaths, PROJECT_ROOT
from wtad.pass1_state import read_json, write_json
from wtad.pass2_sheets import spreadsheet_text
from wtad.pass2_text import TOPICS
from wtad.rq1 import LAYERS
from wtad.stance_model import POST_SEPARATOR, Thresholds
from wtad.stance_sheets import EvidenceSource, Settings, directories, sample_keys, user_sample
from wtad.stance_synthetic import make_outputs


TOPIC = TOPICS[0]
TEXTS = ("=raw", "=raw", "=RAW", "=raw ", "café", "cafe\u0301", "line\r\nbreak", "line\nbreak",
         "eight", "nine", "ten", "eleven", "=raw", "replacement", "fourteen", "fifteen")


def _text(user, index):
    return "one" if user % 2 == 0 and index == 1 else TEXTS[index]


@pytest.fixture
def evidence_archive(tmp_path, monkeypatch):
    paths, coding = DataPaths(tmp_path / "archive"), DataPaths(tmp_path / "coding")
    make_outputs(paths, size=150)
    pass1 = paths.derived / "pass1"
    chunk = pass1 / "authored_text/synthetic.parquet"
    table = pq.read_table(chunk)
    rows = table.to_pylist()
    for row in rows:
        index = row["post_id"] % 100
        if index < len(TEXTS):
            row["text"] = _text(row["user_id"], index)
    pq.write_table(pa.Table.from_pylist(rows, schema=table.schema), chunk)
    manifest = pass1 / "pass1_manifest.json"
    record = read_json(manifest)
    record["member_ranges"]["0"]["files"]["authored_text"]["bytes"] = chunk.stat().st_size
    write_json(manifest, record)
    pass2 = paths.derived / "pass2"
    edges = pass2 / f"interactions_{TOPIC}.parquet"
    pq.write_table(pa.Table.from_pylist([
        {"actor": user, "target_author": 3 - user, "target_post_id": (3 - user) * 100, "layer": layer}
        for user in (1, 2) for layer in LAYERS
    ]), edges)
    manifest = pass2 / "pass2_manifest.json"
    record = read_json(manifest)
    record["private_output_bytes"]["interfaces"][edges.name] = edges.stat().st_size
    write_json(manifest, record)
    monkeypatch.setenv("WTAD_DATA_ROOT", str(paths.root))
    monkeypatch.setenv("WTAD_CODING_ROOT", str(coding.root))
    return paths, coding


def test_distinct_raw_evidence_precedes_the_cap_and_keeps_the_seeded_draw(evidence_archive):
    paths, _ = evidence_archive
    settings = replace(Settings.load(), heldout_size=9)
    with duckdb.connect() as db:
        source = EvidenceSource(paths, TOPIC, db)
        long_accounts = [user for user in source.users() if user.count == 16]
        old = dict(source.posts(long_accounts, cap=12))
        distinct = dict(source.distinct_posts(long_accounts))
        for user in long_accounts:
            offsets = [post % 100 for post, _ in distinct[user.user]]
            assert offsets == [i for i in range(16) if i != 12 and not (i == 1 and user.user % 2)]
            assert len(old[user.user]) == len(distinct[user.user][:12]) == 12
        assert {user.user % 2 for user in long_accounts} == {0, 1}
        predictions = {user.user: {"probability_a": 0.8, "side": "A"} for user in long_accounts}
        first = user_sample(source, TOPIC, "heldout", settings, long_accounts, predictions)
        assert user_sample(source, TOPIC, "heldout", settings, long_accounts, predictions) == first
    rows, summary = first
    assert len(rows) == 9
    assert all(row["evidence_ids"] == [post for post, _ in distinct[row["user"]][:12]] for row in rows)
    assert summary["cap_in_sample"]["posts_shown"] == 9 * 12
    assert summary["cap_in_sample"]["posts_omitted"] == 9 * (16 - 12)


def test_issued_pilot_and_development_bytes_and_aggregate(evidence_archive, monkeypatch):
    _, coding = evidence_archive

    def unexpected_query(*args, **kwargs):
        pytest.fail("Issued pilot and development sheets must keep their original evidence path")

    with monkeypatch.context() as generation:
        generation.setattr(EvidenceSource, "distinct_posts", unexpected_query)
        for stage in ("pilot", "dev"):
            assert main(["stance-sheets", "--stage", stage]) == 0

    issued = [*coding.derived.glob("stance_sheets/*/*/*.csv"), *coding.derived.glob("stance_keys/*/*/*")]
    before = {path: path.read_bytes() for path in issued if path.is_file()}
    assert sum("stance_sheets" in path.parts for path in before) == 10
    with monkeypatch.context() as replay:
        replay.setattr(EvidenceSource, "posts", unexpected_query)
        for stage in ("pilot", "dev"):
            assert main(["stance-sheets", "--stage", stage]) == 0
    assert {path: path.read_bytes() for path in before} == before

    development = [row for topic in TOPICS for stage in ("dev", "dev_reliability")
                   for row in sample_keys(coding, stage, topic, CODERS[0])]
    for row in development:
        ids = json.loads(row["evidence_ids"])
        assert [post % 100 for post in ids] == list(range(len(ids)))
    users = {int(row["user"]) for row in development}
    assert any(int(row["user"]) % 2 == 0 and len(json.loads(row["evidence_ids"])) == 12 for row in development)
    duplicate_users = sum(user % 2 for user in users)
    assert 0 < duplicate_users < len(users)
    result = subprocess.run([sys.executable, "-B", "scripts/count_development_evidence_duplicates.py"],
                            cwd=PROJECT_ROOT, capture_output=True, text=True, check=True)
    assert result.stderr == ""
    assert json.loads(result.stdout) == {"count": duplicate_users, "share": duplicate_users / len(users)}


def test_heldout_cli_exports_the_classifier_evidence_and_matching_keys(evidence_archive, tmp_path, monkeypatch):
    paths, coding = evidence_archive
    assert main(["stance-sheets", "--stage", "pilot"]) == 0
    thresholds = tmp_path / "thresholds.toml"
    thresholds.write_text(f'[{TOPIC}]\nstatus = "frozen"\n', encoding="utf-8")

    classifier_texts = []

    def score(model, texts):
        classifier_texts.extend(texts)
        return np.full(len(texts), 0.9)

    monkeypatch.setattr(stance_workflow, "_frozen_model", lambda *args: (None, Thresholds(0.3, 0.7)))
    monkeypatch.setattr(stance_model, "probability_a", score)
    assert main(["stance-predict", "--topic", TOPIC, "--thresholds", str(thresholds)]) == 0
    model = coding.derived / "stance_keys/model" / TOPIC
    predictions = pq.read_table(model / f"stance_{TOPIC}_{stance_model.METHOD}.parquet").to_pylist()
    prediction_ids = {row["user"]: row["evidence_ids"] for row in predictions if row["evidence_ids"]}
    with duckdb.connect() as db:
        source = EvidenceSource(paths, TOPIC, db)
        eligible = [user.user for user in source.users() if user.count >= source.threshold]
    scored = dict(zip(eligible, classifier_texts, strict=True))
    classifier_texts.clear()
    assert main(["stance-sheets", "--stage", "heldout", "--topic", TOPIC, "--thresholds", str(thresholds)]) == 0
    assert classifier_texts == list(scored.values())
    sheets, _ = directories(coding, "heldout", TOPIC)
    first = CODERS[0]
    name = sheet_name(load_roster()["heldout"][first], "heldout", TOPIC)
    with (sheets / name).open(encoding="utf-8-sig", newline="") as stream:
        displayed = {row["display_id"]: row["text"] for row in csv.DictReader(stream)}
    keys = sample_keys(coding, "heldout", TOPIC, first)
    assert displayed.keys() == {row["display_id"] for row in keys}
    assert any(13 in [post % 100 for post in json.loads(row["evidence_ids"])] for row in keys)
    for row in keys:
        user = int(row["user"])
        ids = json.loads(row["evidence_ids"])
        texts = [_text(user, post % 100) for post in ids]
        assert ids == sorted(ids) and len(texts) == len(set(texts)) <= 12
        assert ids == prediction_ids[user]
        assert scored[user] == POST_SEPARATOR.join(texts)
        assert displayed[row["display_id"]] == spreadsheet_text(scored[user])
