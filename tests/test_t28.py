"""Exercise both rehearsal branches against the issued full-archive layout."""

import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
import tomllib

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from wtad import g2_rehearsal
from wtad.cli import main
from wtad.coding_roster import load_roster, sheet_name
from wtad.config import DataPaths, PROJECT_ROOT
from wtad.g2_feasibility import prediction_binding
from wtad.g2_rehearsal import _inside_git, _neutral_features, _repo_hashes
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.pass2_sheets import write_csv
from wtad.pass2_text import TOPICS
from wtad.rq1 import LAYERS
from wtad.stance_model import METHOD
from wtad.stance_sheets import sample_keys
from wtad.stance_synthetic import make_outputs


PRIVATE_TEXT = "PrivateFixtureEvidence"
FIRST_USER = 104_328_671


@pytest.fixture
def rehearsal_dir(tmp_path):
    candidates = [tmp_path.parent, Path(gettempdir())]
    if os.name == "nt":
        if local := os.environ.get("LOCALAPPDATA"):
            candidates.append(Path(local) / "Temp")
    else:
        candidates.extend((Path("/tmp"), Path("/var/tmp")))
    for base in dict.fromkeys(path.resolve() for path in candidates):
        if base.is_relative_to(PROJECT_ROOT) or _inside_git(base):
            continue
        try:
            scratch = TemporaryDirectory(prefix="wtad-t28-", dir=base)
        except OSError:
            continue
        with scratch as folder:
            yield Path(folder)
        return
    pytest.fail("T28 requires a writable temporary directory outside every Git repository.")


def _hashes(path):
    return {file.relative_to(path): sha256(file.read_bytes()).hexdigest() for file in path.rglob("*") if file.is_file()}


def _real_layout(root, coding, monkeypatch, capsys):
    fixture = DataPaths(root)
    make_outputs(fixture, size=750)
    fixture.raw.mkdir()
    text_chunk = fixture.derived / "pass1/authored_text/synthetic.parquet"
    evidence = pq.read_table(text_chunk).to_pylist()
    duplicate_users = {row["user_id"] for row in evidence if row["post_id"] % 100 == 15 and row["user_id"] % 5 == 0}
    first_text = {row["user_id"]: row["text"] for row in evidence if row["post_id"] % 100 == 0}
    for row in evidence:
        offset = row["post_id"] % 100
        if row["user_id"] in duplicate_users and offset in (1, 12):
            row["text"] = first_text[row["user_id"]]
            if offset == 1:
                offset = 0
        row["text"] = f"{PRIVATE_TEXT} {row['text']} 🔒 {offset}"
        row["user_id"] += FIRST_USER
    pq.write_table(pa.Table.from_pylist(evidence), text_chunk)
    pass1 = fixture.derived / "pass1/pass1_manifest.json"
    pass1_manifest = read_json(pass1)
    pass1_manifest["member_ranges"]["0"]["files"]["authored_text"]["bytes"] = text_chunk.stat().st_size
    write_json(pass1, pass1_manifest)
    retained = fixture.derived / "pass2"
    pass2_manifest = read_json(retained / "pass2_manifest.json")
    sizes = pass2_manifest["private_output_bytes"]["interfaces"]
    for topic in TOPICS:
        users_file = retained / f"users_{topic}.parquet"
        users = pq.read_table(users_file).to_pylist()
        for row in users:
            row["user"] += FIRST_USER
        pq.write_table(pa.Table.from_pylist(users), users_file)
        sizes[users_file.name] = users_file.stat().st_size
        accounts = [row["user"] for row in users if row["evidence_posts"] >= 3]
        edges = []
        for number, layer in enumerate(LAYERS):
            for index, author in enumerate(accounts):
                for offset in range(number * 7 + 1, number * 7 + 8):
                    edges.append({"actor": accounts[(index + offset) % len(accounts)], "target_author": author,
                                  "target_post_id": (author - FIRST_USER) * 100, "layer": layer})
        interactions = retained / f"interactions_{topic}.parquet"
        pq.write_table(pa.Table.from_pylist(edges), interactions)
        sizes[interactions.name] = interactions.stat().st_size
    write_json(retained / "pass2_manifest.json", pass2_manifest)
    topicality = fixture.derived / "coding_sheets"
    topicality.mkdir()
    roster = load_roster()
    for topic in TOPICS:
        top_name = sheet_name(roster["topicality"]["coder_A"], "topicality", topic)
        write_csv(topicality / top_name, ("display_id", "text", "topical_yes_no"),
                  [{"display_id": "PrivateTopicalityId", "text": PRIVATE_TEXT, "topical_yes_no": ""}])
        for layer in LAYERS:
            (topicality / f"hand_trace_{topic}_{layer}.csv").write_text("text\n" + PRIVATE_TEXT, encoding="utf-8")
    follow_index = fixture.derived / "follow/index"
    follow_index.mkdir(parents=True)
    write_json(follow_index / "manifest.json", {"fixture": True})
    monkeypatch.setenv("WTAD_DATA_ROOT", str(root))
    monkeypatch.setenv("WTAD_CODING_ROOT", str(coding))
    assert main(["stance-sheets", "--stage", "pilot"]) == 0
    assert main(["stance-sheets", "--stage", "dev"]) == 0
    assert main(["coding-outboxes", "--require-initial"]) == 0
    stage = coding / "derived/stance_keys/dev_reliability" / TOPICS[0]
    (stage / "pre_adjudication.csv").write_text("old human labels must stay out of rehearsal", encoding="utf-8")
    person = roster["dev_reliability"]["coder_A"]
    old_return = coding / "derived/inbox" / person.lower() / sheet_name(person, "dev_reliability", TOPICS[0])
    old_return.write_text("old return must stay out of rehearsal", encoding="utf-8")
    capsys.readouterr()


def _run(source, workspace, mode, *flags):
    return subprocess.run(
        [sys.executable, "-B", "-m", "wtad", "rehearse-g2", "--source", str(source), "--workspace", str(workspace),
         "--mode", mode, *flags],
        cwd=PROJECT_ROOT, env=os.environ | {"PYTHONIOENCODING": "utf-8"},
        capture_output=True, text=True, encoding="utf-8", check=False,
    )


@pytest.mark.slow
@pytest.mark.parametrize("mode", ["pass", "fail"])
def test_rehearsal_real_layout(rehearsal_dir, monkeypatch, capsys, mode):
    source = rehearsal_dir / "archive"
    coding = rehearsal_dir / "coding" if mode == "pass" else source
    workspace = rehearsal_dir / "rehearsal"
    _real_layout(source, coding, monkeypatch, capsys)
    before = _hashes(source), _hashes(coding), _repo_hashes()
    result = _run(source, workspace, mode, "--keep")
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    assert (_hashes(source), _hashes(coding), _repo_hashes()) == before
    assert "source SHA-256 unchanged" in result.stdout
    assert "repository SHA-256 unchanged" in result.stdout
    assert all(secret not in result.stdout for secret in (PRIVATE_TEXT, str(FIRST_USER), "PrivateTopicalityId"))
    private = DataPaths(workspace)
    assert not any((private.derived / name).exists() for name in ("pass1", "pass2", "follow"))
    thresholds = workspace / "repo/config/stance_thresholds.toml"
    manifest = source / "derived/pass2/pass2_manifest.json"
    approved = tomllib.loads(thresholds.read_text(encoding="utf-8"))
    predictions = {}
    for topic in TOPICS:
        keys = sample_keys(private, "dev_reliability", topic, "coder_A")
        assert all(row["display_id"] not in result.stdout and row["user"] not in result.stdout for row in keys)
        model = private.derived / "stance_keys/model" / topic
        proposal = tomllib.loads((model / "threshold_proposal.toml").read_text(encoding="utf-8"))
        assert approved[topic] == proposal[topic] | {"status": "frozen"}
        scores = model / f"stance_{topic}_{METHOD}.parquet"
        binding = prediction_binding(scores, topic, thresholds, file_sha256(manifest))
        assert read_json(model / "predictions.json") == read_json(model / "g2_feasibility.json")["inputs"] == binding
        predictions[topic] = {row["user"]: row["evidence_ids"] for row in pq.read_table(scores).to_pylist()}
    archived = list((private.derived / "inbox").glob("*/_raw/*/excel_return_*"))
    assert len(archived) == 3
    for path in archived:
        with path.open(encoding="cp1252", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=";")
            assert "Import note – rehearsal" in reader.fieldnames
            assert next(reader)["LABEL"].strip() in {"'a'", "'b'", "'neutral'"}
    plan = (workspace / "repo/analysis_plan.md").read_text(encoding="utf-8")
    assert "REHEARSAL" in plan and "FROZEN 2026-12-07" in plan
    assert "REHEARSAL" in thresholds.read_text(encoding="utf-8")
    assert "REHEARSAL" in (workspace / "repo/config/project.toml").read_text(encoding="utf-8")
    if mode == "pass":
        assert "original coding root SHA-256 unchanged" in result.stdout
        assert "G2 PRIMARY israel_palestine 2026-12-08" in plan
        assert "G2 REPLICATION russia_ukraine 2026-12-08" in plan
        roster = load_roster()
        for topic in TOPICS:
            sample = read_json(private.derived / "stance_keys/heldout" / topic / "sample.json")
            subset = sample["coder_b_subset"]
            assert sample["rows"] == 200
            assert sum(row["drawn"] for row in subset["strata"].values()) == 100
            assert subset["predicted_minority_sides"]
            assert sample["prediction_binding"] == read_json(private.derived / "stance_keys/model" / topic / "predictions.json")
            heldout_keys = sample_keys(private, "heldout", topic, "coder_A")
            assert all(json.loads(row["evidence_ids"]) == predictions[topic][int(row["user"])] for row in heldout_keys)
            assert any(len(ids) == 12 and ids[0] + 12 in ids and ids[0] + 1 not in ids
                       for row in heldout_keys if (ids := json.loads(row["evidence_ids"])))
            for person in roster["heldout"].values():
                name = sheet_name(person, "heldout", topic)
                sheet = private.derived / "stance_sheets/heldout" / topic / name
                outbox = private.derived / "outbox" / person.lower() / name
                assert sheet.read_bytes() == outbox.read_bytes()
                assert sheet.relative_to(workspace).as_posix() in result.stdout
        assert "coding-outboxes | exit 0" in result.stdout
    else:
        assert "DID NOT QUALIFY" in result.stdout
        assert "G2 FOLLOW_ONLY israel_palestine 2026-12-08" in result.stdout
        assert "G2 FOLLOW_ONLY israel_palestine 2026-12-08" in plan
        assert not (private.derived / "stance_sheets/heldout").exists()
        assert "coding-outboxes" not in result.stdout


def test_rehearsal_refuses_checkout_and_cleans_setup_failure(rehearsal_dir):
    source = rehearsal_dir / "archive"
    (source / "derived").mkdir(parents=True)
    rejected = _run(source, PROJECT_ROOT / "t28-private-work", "pass")
    assert rejected.returncode == 1
    assert "disjoint from the checkout" in rejected.stdout
    nested = rehearsal_dir / "other-checkout"
    nested.mkdir()
    (nested / ".git").write_text("gitdir: somewhere\n", encoding="utf-8")
    rejected = _run(source, nested / "private-work", "pass")
    assert rejected.returncode == 1
    assert "outside every Git repository" in rejected.stdout
    workspace = rehearsal_dir / "rehearsal"
    workspace.mkdir()
    protected = workspace / "already-here.txt"
    protected.write_text("keep me", encoding="utf-8")
    rejected = _run(source, workspace, "fail")
    assert rejected.returncode == 1 and "empty or absent" in rejected.stdout
    assert protected.read_text(encoding="utf-8") == "keep me"
    protected.unlink()
    failed = _run(source, workspace, "pass")
    assert failed.returncode == 1
    assert "setup | exit 1" in failed.stdout and "workspace removed" in failed.stdout
    assert f"derived/stance_keys/pilot/{TOPICS[0]}/sample.json" in failed.stdout
    assert not workspace.exists()


@pytest.fixture
def audit_run(rehearsal_dir, monkeypatch):
    source = rehearsal_dir / "archive"
    coding = rehearsal_dir / "coding"
    workspace = rehearsal_dir / "run"
    archive = DataPaths(source)
    make_outputs(archive, size=1)
    for topic in TOPICS:
        (archive.derived / "pass2" / f"interactions_{topic}.parquet").touch()
    (archive.derived / "coding_sheets").mkdir()
    (coding / "derived").mkdir(parents=True)
    follow = archive.derived / "follow/index"
    follow.mkdir(parents=True)
    write_json(follow / "manifest.json", {"fixture": True})
    monkeypatch.setenv("WTAD_CODING_ROOT", str(coding))
    monkeypatch.setattr(g2_rehearsal, "_copy_inputs", lambda *args: None)
    run_process = subprocess.run

    def rehearse(during_chain=lambda: None):
        def run(command, **kwargs):
            if kwargs.get("cwd") == workspace / "repo":
                during_chain()
                return subprocess.CompletedProcess(command, 0)
            return run_process(command, **kwargs)

        monkeypatch.setattr(subprocess, "run", run)
        return g2_rehearsal.rehearse(source, workspace, "pass", keep=False)

    return source, coding, rehearse


def test_rehearsal_ignores_unreadable_files_outside_scope(audit_run, monkeypatch, capsys):
    source, _, rehearse = audit_run
    outside = [source / "derived" / name for name in (
        "pass1_trial_2000tthreee/blocked.parquet", "pass2_trial_2000tthreee/blocked.parquet",
        "pass2/unused.parquet", "pass1/authored_text/unlisted.parquet", "follow/index/followees.npy",
        "coding_sheets/unrelated.csv",
    )]
    for path in outside:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    open_path = Path.open

    def deny(self, *args, **kwargs):
        if self in outside:
            raise PermissionError("fixture read denied")
        return open_path(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny)
    assert rehearse() == 0
    output = capsys.readouterr().out
    assert "isolation | exit 0" in output
    assert all(path.relative_to(source).as_posix() not in output for path in outside)


@pytest.mark.parametrize(("root", "relative"), [
    ("source", f"derived/pass2/users_{TOPICS[0]}.parquet"),
    ("source", "derived/pass1/authored_text/synthetic.parquet"),
    ("coding", "derived/inbox/restricted.csv"),
])
def test_rehearsal_reports_unreadable_scoped_file(audit_run, monkeypatch, capsys, root, relative):
    source, coding, rehearse = audit_run
    blocked = (source if root == "source" else coding) / relative
    blocked.parent.mkdir(parents=True, exist_ok=True)
    blocked.touch()
    open_path = Path.open

    def deny(self, *args, **kwargs):
        if self == blocked:
            raise PermissionError("fixture read denied")
        return open_path(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny)
    assert rehearse(lambda: pytest.fail("A scoped access failure must stop setup")) == 1
    output = capsys.readouterr().out
    assert "setup | exit 1" in output
    assert f"Cannot read scoped path {relative}" in output
    assert str(blocked) not in output and blocked.as_posix() not in output


@pytest.mark.parametrize("tree", ["inbox", "outbox", "stance_sheets", "stance_keys", "coding_sheets",
                                  "coding_keys", "diagnostics", "manifests"])
def test_rehearsal_detects_a_write_in_each_coding_tree(audit_run, capsys, tree):
    _, coding, rehearse = audit_run

    def write():
        target = coding / "derived" / tree / "new.txt"
        target.parent.mkdir()
        target.write_text("changed", encoding="utf-8")

    assert rehearse(write) == 1
    assert "original coding root SHA-256 changed" in capsys.readouterr().out


@pytest.mark.parametrize("relative", [
    "pass2/pass2_manifest.json", *(f"pass2/{kind}_{topic}.parquet" for topic in TOPICS
                                  for kind in ("interactions", "users")),
    "follow/index/manifest.json", "pass1/pass1_manifest.json", "pass1/authored_text/synthetic.parquet",
    f"coding_sheets/hand_trace_{TOPICS[0]}_{LAYERS[0]}.csv",
])
def test_rehearsal_detects_a_write_to_each_archive_input(audit_run, capsys, relative):
    source, _, rehearse = audit_run
    target = source / "derived" / relative

    def write():
        if relative == "follow/index/manifest.json":
            metadata = target.stat()
            target.write_bytes(target.read_bytes().replace(b"true", b"null"))
            os.utime(target, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
        else:
            with target.open("ab") as stream:
                stream.write(b"\n")

    assert rehearse(write) == 1
    assert "source SHA-256 changed" in capsys.readouterr().out


def test_neutral_rule_ignores_vocabulary_and_spreadsheet_escape():
    assert _neutral_features("The boats and rafts.") == _neutral_features("The trees and ferns.")
    assert _neutral_features("=The boats and rafts.") == _neutral_features("'=The boats and rafts.")
    assert _neutral_features("The boats") == _neutral_features("The boats (#topic) @did.example https://site/the")
