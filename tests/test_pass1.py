import ast
from hashlib import sha1, sha256
import gzip
from importlib.util import resolve_name
import json
import os
from pathlib import PurePosixPath
import shutil
import stat
import subprocess
import sys
from time import perf_counter, sleep

import pyarrow.parquet as pq
import pytest

from tests.fixture.generate import fixture_rows, write_fixture
from wtad.config import DataPaths, PROJECT_ROOT
from wtad.pass1 import SCHEMAS, Settings, decode_row, pass1_directory, row_fingerprint, run_pass1
from wtad.pass1_reconcile import count_csv, reconcile, scratch_directory
from wtad.pass1_state import (
    CONFIG_FILES, PASS1_MODULES, RELEASE_MANIFEST, git_state, read_json, release_inputs,
    run_lock, run_provenance, write_json,
)
from wtad.pass1_text import match_form, sampled, text_hash
from wtad.records import classify, classify_repeated_post_id


def prepare(root, records=None, invalid_lines=None):
    paths = DataPaths(root)
    archive, interactions = write_fixture(paths.raw, records, invalid_lines)
    manifest = paths.derived / RELEASE_MANIFEST
    manifest.parent.mkdir(parents=True)
    write_json(manifest, {"files": {
        path.name: {"bytes": path.stat().st_size, "sha256": sha256(path.read_bytes()).hexdigest()}
        for path in (archive, interactions)
    }})
    return paths


@pytest.fixture
def destination(tmp_path):
    project = tmp_path / "report"
    (project / "config").mkdir(parents=True)
    for name in (*CONFIG_FILES, "config/project.toml", "uv.lock"):
        shutil.copyfile(PROJECT_ROOT / name, project / name)
    shutil.copytree(PROJECT_ROOT / "src/wtad", project / "src/wtad",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return project


def fixture_git(project, *args):
    subprocess.run(
        ["git", "-c", "core.excludesFile=", "-c", "user.name=WTAD test",
         "-c", "user.email=wtad@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=project, check=True,
    )


@pytest.fixture
def finished_checkout(tmp_path, destination):
    fixture_git(destination, "init", "--quiet", "--template=")
    paths = prepare(tmp_path / "data")
    manifest = run_pass1(paths, project=destination, workers=1)
    yield paths, destination, manifest
    if os.name == "nt":
        # Git creates read-only loose objects. Clear the flag for pytest's cleanup.
        for path in (destination / ".git/objects").glob("*/*"):
            if path.is_file():
                path.chmod(stat.S_IWRITE)


def test_reuse_key_covers_pass1_package_imports():
    required = {"src/wtad/__init__.py", "src/wtad/pass1.py"}
    for filename in PASS1_MODULES:
        package = ".".join(PurePosixPath(filename).parts[1:-1])
        tree = ast.parse((PROJECT_ROOT / filename).read_bytes(), filename=filename)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = resolve_name("." * node.level + (node.module or ""), package)
                names = [base, *(f"{base}.{alias.name}" for alias in node.names)]
            else:
                continue
            for name in names:
                parts = name.split(".")
                if parts[0] != "wtad":
                    continue
                module = "src/" + "/".join(parts) + ".py"
                if (PROJECT_ROOT / module).is_file():
                    required.add(module)
                for depth in range(1, len(parts) + 1):
                    initializer = "src/" + "/".join(parts[:depth]) + "/__init__.py"
                    if (PROJECT_ROOT / initializer).is_file():
                        required.add(initializer)
    missing = required.difference(PASS1_MODULES)
    assert not missing, f"Add imported package modules to PASS1_MODULES: {', '.join(sorted(missing))}"


@pytest.mark.slow
def test_finished_reuse_survives_first_commit(finished_checkout):
    paths, project, manifest = finished_checkout
    before = manifest["provenance"]["git"]
    assert before["head"] is None and before["dirty"]
    fixture_git(project, "add", ".")
    fixture_git(project, "commit", "--quiet", "--no-verify", "-m", "Fixture checkout")
    after = git_state(project)
    assert after["head"] and not after["dirty"]
    assert after["diff_sha256"] == sha256(b"").hexdigest() != before["diff_sha256"]
    assert run_pass1(paths, project=project) == manifest
    assert reconcile(paths, project=project)[0]["posts"]["rows"] == manifest["row_counts"]["posts"]
    assert "already complete" in (pass1_directory(paths, None) / "pass1.log").read_text()


@pytest.mark.slow
def test_finished_reuse_survives_unrelated_source_and_lockfile(finished_checkout):
    paths, project, manifest = finished_checkout
    (project / "src/wtad/unrelated.py").write_text("unrelated = True\n", encoding="utf-8")
    for filename in ("src/wtad/cli.py", "src/wtad/pass1_reconcile.py", "uv.lock"):
        with (project / filename).open("ab") as stream:
            stream.write(b"\n# Unrelated fixture change\n")
    before = manifest["provenance"]
    after = run_provenance(project)
    assert after["git"]["diff_sha256"] != before["git"]["diff_sha256"]
    assert after["uv_lock_sha256"] != before["uv_lock_sha256"]
    assert run_pass1(paths, project=project) == manifest
    assert reconcile(paths, project=project)[0]["posts"]["rows"] == manifest["row_counts"]["posts"]


@pytest.mark.slow
def test_finished_reuse_survives_project_threshold_edit(finished_checkout):
    paths, project, manifest = finished_checkout
    assert set(manifest["reuse_components"]["config"]) == {
        "config/pass1.toml", "config/superset_terms.toml",
    }
    project_config = project / "config/project.toml"
    original = project_config.read_bytes()
    threshold = b"minimum_development_reliability_kappa = 0.60"
    assert threshold in original
    project_config.write_bytes(original.replace(threshold, b"minimum_development_reliability_kappa = 0.65", 1))
    assert run_pass1(paths, project=project) == manifest
    assert reconcile(paths, project=project)[0]["posts"]["rows"] == manifest["row_counts"]["posts"]


@pytest.mark.parametrize(("filename", "old", "new", "component"), [
    ("src/wtad/records.py", b"", b"# Fixture change\n", r"modules\.src/wtad/records\.py"),
    ("config/pass1.toml", b"sampling = 20261129", b"sampling = 20261130", r"config\.config/pass1\.toml"),
    ("config/superset_terms.toml", b'"gaza strip"', b'"gaza city"', r"config\.config/superset_terms\.toml"),
])
def test_reuse_reports_changed_source_or_config(finished_checkout, filename, old, new, component):
    paths, project, _ = finished_checkout
    path = project / filename
    original = path.read_bytes()
    assert old in original
    path.write_bytes(original.replace(old, new, 1))
    with pytest.raises(ValueError, match=component):
        run_pass1(paths, project=project)
    with pytest.raises(ValueError, match=component):
        reconcile(paths, project=project)


def test_reuse_checks_manifest_identity_without_comparing_input_mtime(finished_checkout):
    paths, project, manifest = finished_checkout
    name = "interactions.csv.gz"
    csv = paths.raw / name
    info = csv.stat()
    os.utime(csv, ns=(info.st_atime_ns, info.st_mtime_ns + 5_000_000_000))
    assert csv.stat().st_mtime_ns != manifest["inputs"][name]["mtime_ns"]
    assert run_pass1(paths, project=project) == manifest
    assert reconcile(paths, project=project)[0]["posts"]["rows"] == manifest["row_counts"]["posts"]

    source = paths.derived / RELEASE_MANIFEST
    verified = read_json(source)
    verified["files"][name]["sha256"] = "0" * 64
    write_json(source, verified)
    with pytest.raises(ValueError, match=r"inputs\.interactions\.csv\.gz"):
        run_pass1(paths, project=project)
    with pytest.raises(ValueError, match=r"inputs\.interactions\.csv\.gz"):
        reconcile(paths, project=project)


def test_reconciliation_reports_legacy_manifest(finished_checkout):
    paths, project, manifest = finished_checkout
    del manifest["reuse_key"]
    source = pass1_directory(paths, None) / "pass1_manifest.json"
    write_json(source, manifest)
    with pytest.raises(ValueError, match=r"pass1_manifest\.json: missing pass-1 reuse key"):
        reconcile(paths, project=project)
    with pytest.raises(ValueError, match=r"pass1_manifest\.json: missing pass-1 reuse key"):
        run_pass1(paths, project=project)


def test_words_phrases_and_hashes(destination):
    (destination / "config/project.toml").unlink()
    settings = Settings.load(destination)
    assert (settings.window_start, settings.window_end) == (202302170000, 202403182359)
    assert match_form("ＧＡＺＡ Straße") == "gaza strasse"
    assert settings.dictionary.match("ＧＡＺＡ ＳＴＲＩＰ! #CeaseFire cease-fire @@123 #WestBank; УКРАЇНА") == [
        "cease fire", "ceasefire", "gaza", "gaza strip", "westbank", "україна",
    ]
    assert settings.dictionary.match("Gazalike ceasefire_something israelxyz @123 @@456") == []
    assert settings.dictionary.match("free\tPALESTINE; military\naid; leopard-2") == [
        "free palestine", "leopard 2", "military aid", "palestine",
    ]
    assert text_hash("e\u0301\r\nabc\r") == sha1("é\nabc\n".encode()).digest()
    assert text_hash("Gaza") != text_hash("gaza")
    assert text_hash(None) is None
    assert text_hash("") == sha1(b"").digest()
    assert [post_id for post_id in range(1000) if sampled(post_id, settings.seed)] == [52]
    assert [post_id for post_id in range(1000) if sampled(post_id, settings.seed + 1)] != [52]


def test_fingerprints_follow_t2_on_fixture():
    rows = fixture_rows()
    base = rows["resolved_reply"]
    for name in ("exact_duplicate", "post_id_collision"):
        other = rows[name]
        assert (row_fingerprint(base) == row_fingerprint(other)) == (
            classify_repeated_post_id(base, other) == "exact_duplicate"
        )
    assert row_fingerprint(base) == row_fingerprint(dict(reversed(list(base.items()))))
    assert row_fingerprint(base) != row_fingerprint(base | {"sent_label": 1})
    assert decode_row(json.dumps(base).encode()) == base
    assert decode_row(b'{"smaller": -2}') == {"smaller": -2}


def test_provenance_and_lock(tmp_path):
    paths = prepare(tmp_path)
    source = paths.derived / RELEASE_MANIFEST
    inputs = release_inputs(paths.raw, source)
    assert inputs["user_posts.tar.gz"]["sha256"] == sha256((paths.raw / "user_posts.tar.gz").read_bytes()).hexdigest()
    assert len(git_state(PROJECT_ROOT)["diff_sha256"]) == 64
    with run_lock(tmp_path):
        with pytest.raises(RuntimeError, match="active writer"), run_lock(tmp_path):
            pass
    with run_lock(tmp_path):
        pass
    with (paths.raw / "user_posts.tar.gz").open("ab") as stream:
        stream.write(b"synthetic mutation")
    with pytest.raises(ValueError, match="verified manifest entry"):
        release_inputs(paths.raw, source)


def test_reconcile_scratch_removes_killed_runs_but_not_a_live_one(tmp_path):
    orphan = tmp_path / "reconcile-killed"
    (orphan / "duckdb").mkdir(parents=True)
    (orphan / "duckdb" / "spill.tmp").write_bytes(b"synthetic")
    (tmp_path / "posts").mkdir()
    with scratch_directory(tmp_path) as scratch:
        assert not orphan.exists() and (tmp_path / "posts").is_dir()
        assert scratch.is_dir() and scratch.name.startswith("reconcile-")
        with pytest.raises(RuntimeError, match="active writer"), scratch_directory(tmp_path):
            pass
        assert scratch.is_dir()
    assert not scratch.exists()


@pytest.mark.slow
def test_full_fixture_schemas_actions_and_aggregates(tmp_path, destination):
    records = fixture_rows()
    settings = Settings.load(PROJECT_ROOT)
    eligible_id = next(post_id for post_id in range(100, 10_000) if sampled(post_id, settings.seed))
    records["topic"] = records["b1_plain_2"] | {
        "post_id": eligible_id, "text": "#Ceasefire for Gaza; Slava Ukraini.",
    }
    records["carried_topic"] = records["worked_cross_1"] | {
        "post_id": eligible_id + 1, "repost_from": eligible_id, "text": records["topic"]["text"],
    }
    records["dual"]["text"] = "  Exactly.\n"
    records["repost_of_dual"]["text"] = records["dual"]["text"]
    records["blank_text"] = records["b1_plain_2"] | {"post_id": 30, "text": " \t\n\u00a0"}
    records["empty_text"] = records["b1_plain_2"] | {"post_id": 31, "text": ""}
    records["null_text"] = records["b1_plain_2"] | {"post_id": 32, "text": None}
    paths = prepare(tmp_path / "data", records)
    manifest = run_pass1(paths, members_per_chunk=2, workers=1)
    out = pass1_directory(paths, None)
    assert manifest["scope"] == "full"
    assert manifest["members"] == 5
    assert [entry["member_range"] for entry in manifest["member_ranges"].values()] == [[1, 2], [3, 4], [5, 5]]
    assert set(manifest["inputs"]) == {"user_posts.tar.gz", "interactions.csv.gz"}
    assert manifest["peak_rss_bytes"] > 0
    assert f"rows={len(records)}" in (out / "pass1.log").read_text()
    for name, schema in SCHEMAS.items():
        actual = pq.ParquetDataset(out / name).read()
        assert actual.schema == schema
        assert actual.num_rows == manifest["row_counts"][name]
    exclusions = {"whitespace_only": 1, "empty": 1, "null_or_missing": 1}
    assert manifest["excluded_authored_text"] == exclusions
    for marker_name, chunk in manifest["member_ranges"].items():
        assert read_json(out / "_chunks" / marker_name) == chunk
        parquet = pq.ParquetFile(out / "authored_text" / chunk["files"]["authored_text"]["name"])
        assert parquet.metadata.num_rows == chunk["row_counts"]["authored_text"]
    assert sum(chunk["excluded_authored_text"]["whitespace_only"]
               for chunk in manifest["member_ranges"].values()) == 1
    posts = pq.ParquetDataset(out / "posts").read().to_pylist()
    assert [(row["member_ordinal"], row["row_in_member"]) for row in posts] == sorted(
        (row["member_ordinal"], row["row_in_member"]) for row in posts
    )
    assert next(row for row in posts if row["post_id"] == 0)["repost_from"] is None
    assert next(row for row in posts if row["post_id"] == 0)["in_window"]
    assert next(row for row in posts if row["post_id"] == 4)["in_window"]
    assert not next(row for row in posts if row["post_id"] == 7)["in_window"]
    assert next(row for row in posts if row["post_id"] == 9)["langs_null"]
    actions = pq.ParquetDataset(out / "actions").read().to_pylist()
    by_address = {(row["member_ordinal"], row["row_in_member"]): row for row in posts}
    assert all(a["source_post_id"] == by_address[a["member_ordinal"], a["row_in_member"]]["post_id"] for a in actions)
    expected = [action for row in records.values() for action in classify(row)]
    assert sorted((a["layer"], a["time_kind"], tuple(a["flags"])) for a in actions) == sorted(
        (a.layer, a.time_kind, tuple(sorted(a.flags))) for a in expected
    )
    authored = pq.ParquetDataset(out / "authored_text").read().to_pylist()
    repost_ids = {row["post_id"] for row in records.values() if row["repost_from"] is not None}
    assert len(authored) == len(records) - len(repost_ids) - sum(exclusions.values())
    assert {row["post_id"] for row in authored}.isdisjoint(repost_ids | {30, 31, 32})
    dual = [row for row in authored if row["post_id"] == records["dual"]["post_id"]]
    assert len(dual) == 1
    assert dual[0]["text"] == records["dual"]["text"]
    assert not next(row for row in authored if row["post_id"] == 8)["lang_eng"]
    assert not next(row for row in authored if row["post_id"] == 7)["in_window"]
    assert pq.ParquetDataset(out / "authored_text_candidates").read()["post_id"].to_pylist() == [eligible_id]
    assert pq.ParquetDataset(out / "random_text_sample").read()["post_id"].to_pylist() == [eligible_id]
    hashes = {p["post_id"]: p["text_sha1"] for p in posts}
    assert hashes[eligible_id] == hashes[eligible_id + 1] == text_hash(records["topic"]["text"])
    assert hashes[30] == text_hash(" \t\n\u00a0")
    assert hashes[31] == sha1(b"").digest()
    assert hashes[32] is None
    summary, path = reconcile(paths, project=destination, members_per_chunk=2, shard_size=5)
    assert read_json(path) == summary
    assert summary["posts"]["rows"] == len(records)
    assert summary["posts"]["distinct_users"] == 5
    assert summary["posts"]["outside_window"] == 1
    assert sum(summary["record_types"].values()) == len(records)
    assert summary["record_types"]["repost_of_dual_action"] == 1
    assert summary["record_types"]["authored_dual_action"] == 1
    assert [entry["self_edges"] for entry in summary["actions_by_layer"].values()] == [1, 1, 1]
    ids = summary["id_space"]
    assert ids["repeat_rows"] == 2
    assert ids["exact_duplicate_rows"] == ids["different_content_extra_rows"] == 1
    assert ids["distinct_post_ids"] == len(records) - 2
    assert ids["gaps_from_zero_to_max"] == eligible_id + 2 - ids["distinct_post_ids"]
    assert ids["references"]["reply"]["non_null_reference_ids"] > ids["references"]["reply"]["rows_with_matching_id"]
    assert all(entry["author_consistency_share"] == 1 for entry in ids["references"].values())
    assert not ids["stop_the_line"]
    assert summary["interactions"]["zero_only_author_rows_omitted_by_gate"] == 1
    assert summary["interactions"]["publisher_gate_difference_from_comparable_csv"] == 0
    assert summary["text"]["authored_text_rows"] == summary["table_row_counts"]["authored_text"] == len(authored)
    assert summary["text"]["excluded_authored_text"] == exclusions
    assert summary["text"]["repost_hash_rows"] == len(repost_ids)
    assert summary["text"]["empty_text_hash_rows"] == 1
    assert not summary["invalid_rows"]["stop_the_line"]
    assert all(topic["by_term"]["ceasefire"] == 1 for topic in summary["text"]["by_topic"].values())
    assert all(topic["hit_rows"] == 1 for topic in summary["text"]["by_topic"].values())


def test_prefix_cross_author_collision_and_csv_comparison(tmp_path, destination):
    records = fixture_rows()
    records["wrong_author"] = records["unresolved_reply"] | {"post_id": 88, "reply_to": 6, "replied_author": 3}
    records["multiple_authors"] = records["b1_plain_2"] | {"post_id": 6, "user_id": 1}
    paths = prepare(tmp_path / "data", records)
    run_pass1(paths, 2, members_per_chunk=1, trial_suffix="b", workers=1)
    summary, _ = reconcile(paths, 2, project=destination, members_per_chunk=1, trial_suffix="b")
    assert summary["scope"] == "prefix"
    assert summary["source_directory"] == "pass1_trial_2b"
    assert summary["posts"]["members"] == 2
    assert summary["posts"]["difference_from_published_rows"] is None
    assert summary["id_space"]["ids_with_multiple_authors"] == 1
    assert summary["id_space"]["references"]["reply"]["matched_id_with_multiple_authors"] == 1
    assert summary["id_space"]["references"]["reply"]["rows_with_author_disagreement"] == 1
    assert summary["id_space"]["references"]["quote"]["author_consistency_share"] == 1
    assert summary["id_space"]["stop_the_line"]
    projected = summary["interactions"]["projected_row_multiset_difference"]
    assert projected["gate_rows"] == projected["csv_rows"]
    assert projected["jsonl_only_rows"] == projected["csv_only_rows"] == 0


def test_csv_residual_and_unterminated_record(tmp_path, destination):
    paths = prepare(tmp_path / "data")
    csv = paths.raw / "interactions.csv.gz"
    with gzip.open(csv, "ab") as stream:
        stream.write(b"9,1,None,None,None,202310071200")
    source = paths.derived / RELEASE_MANIFEST
    manifest = read_json(source)
    manifest["files"][csv.name] = {"bytes": csv.stat().st_size, "sha256": sha256(csv.read_bytes()).hexdigest()}
    write_json(source, manifest)
    run_pass1(paths, workers=1)
    report, _ = reconcile(paths, project=destination)
    summary = report["interactions"]
    assert count_csv(csv) == summary["csv_rows"]
    assert summary["publisher_gate_difference_from_comparable_csv"] == -1
    assert summary["projected_row_multiset_difference"]["csv_only_rows"] == 1


@pytest.mark.slow
def test_parallel_invalid_rows_and_killed_writer_restart(tmp_path, destination, monkeypatch, capsys):
    records = fixture_rows()
    records["a1_plain"]["text"] = " \t"
    bad_type = (json.dumps(records["first_minute"] | {"text": ["synthetic", "wrong type"]}) + "\n").encode()
    bad_lines = [b"{broken json}\n", b'{"text": "\xff"}\n', bad_type]
    paths = prepare(tmp_path / "interrupted", records, {2: bad_lines})
    clean_paths = prepare(tmp_path / "clean", records, {2: bad_lines})
    parallel_paths = prepare(tmp_path / "parallel", records, {2: bad_lines})
    out = pass1_directory(paths, None)
    signalled = tmp_path / "ready"
    script = """
from pathlib import Path
import sys
import time
from wtad.config import DataPaths
from wtad import pass1

write_json = pass1.write_json
def interrupted_publish(path, data):
    if path.name == 'chunk-000002.json':
        Path(sys.argv[2]).touch()
        time.sleep(60)
    write_json(path, data)

pass1.write_json = interrupted_publish
pass1.run_pass1(DataPaths(Path(sys.argv[1])), members_per_chunk=2, workers=3)
"""
    process = subprocess.Popen([sys.executable, "-c", script, str(paths.root), str(signalled)],
                               stderr=subprocess.PIPE)
    try:
        deadline = perf_counter() + 20
        while not signalled.exists() and process.poll() is None and perf_counter() < deadline:
            sleep(0.02)
        assert signalled.exists()
        marker = out / "_chunks/chunk-000001.json"
        assert marker.is_file()
        assert (out / "posts/chunk-000002.parquet").is_file()
        assert (out / "invalid_rows/chunk-000002.parquet").is_file()
        assert not (out / "_chunks/chunk-000002.json").exists()
        first_chunks = [out / table / "chunk-000001.parquet" for table in ("posts", "authored_text")]
        before = [file.stat().st_mtime_ns for file in first_chunks]
        with pytest.raises(RuntimeError, match="active writer"), run_lock(out):
            pass
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=10)
    resumed = run_pass1(paths, members_per_chunk=2, workers=2)
    clean = run_pass1(clean_paths, members_per_chunk=2, workers=1)
    parallel = run_pass1(parallel_paths, members_per_chunk=2, workers=3)
    assert resumed["row_counts"] == clean["row_counts"] == parallel["row_counts"]
    assert resumed["reuse_key"] == clean["reuse_key"] == parallel["reuse_key"]
    assert resumed["input_rows"] == len(records) + 3
    assert resumed["row_counts"]["posts"] == len(records)
    assert resumed["row_counts"]["invalid_rows"] == 3
    errors = ["JSONDecodeError", "UnicodeDecodeError", "RowSchemaError"]
    assert resumed["invalid_by_class"] == dict.fromkeys(errors, 1)
    quarantined = pq.ParquetDataset(out / "invalid_rows").read().to_pylist()
    assert [r["raw_bytes"] for r in quarantined] == bad_lines
    assert [r["line_length"] for r in quarantined] == [len(line) for line in bad_lines]
    assert [r["line_sha256"] for r in quarantined] == [sha256(line).digest() for line in bad_lines]
    assert [r["error_class"] for r in quarantined] == errors
    assert "expected a string" in quarantined[2]["error_message"]
    assert [(r["member_ordinal"], r["row_in_member"], r["member_name"]) for r in quarantined] == [
        (3, row, "user_posts/2.jsonl") for row in (2, 3, 4)]
    assert (3, 5) in {(r["member_ordinal"], r["row_in_member"]) for r in pq.ParquetDataset(out / "posts").read().to_pylist()}
    assert resumed["excluded_authored_text"] == clean["excluded_authored_text"]
    assert resumed["excluded_authored_text"]["whitespace_only"] == 1
    assert [file.stat().st_mtime_ns for file in first_chunks] == before
    assert "skipped chunk-000001" in (out / "pass1.log").read_text()
    clean_out = pass1_directory(clean_paths, None)
    parallel_out = pass1_directory(parallel_paths, None)
    for chunk in clean["member_ranges"].values():
        for table, info in chunk["files"].items():
            filename = info["name"]
            assert (out / table / filename).read_bytes() == (clean_out / table / filename).read_bytes() == (
                parallel_out / table / filename).read_bytes()
    assert run_pass1(paths, members_per_chunk=2) == resumed
    with pytest.raises(ValueError, match=r"options\.members_per_chunk"):
        run_pass1(paths)
    with pytest.raises(ValueError, match=r"options\.members_per_chunk"):
        reconcile(paths)
    report, _ = reconcile(paths, project=destination, members_per_chunk=2)
    assert report["invalid_rows"]["by_error_class"] == dict.fromkeys(errors, 1)
    assert report["invalid_rows"]["stop_the_line"]
    from wtad import cli
    monkeypatch.setattr(cli, "load_paths", lambda: paths)
    monkeypatch.setattr("wtad.pass1_reconcile.reconcile",
                        lambda paths, limit, **opts: reconcile(paths, limit, project=destination, members_per_chunk=2, **opts))
    assert cli.main(["pass1-reconcile"]) == 2
    captured = capsys.readouterr()
    assert "Invalid rows: 3" in captured.out
    assert "invalid rows exceed 10 per million" in captured.err
