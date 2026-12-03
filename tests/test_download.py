import hashlib
from io import BytesIO
import json
from subprocess import CompletedProcess

import pytest

from scripts import download

NAME = "release.bin"
CONTENT = b"abcdefghi"
MD5 = hashlib.md5(CONTENT, usedforsecurity=False).hexdigest()
SHA256 = hashlib.sha256(CONTENT).hexdigest()
REQUEST_SEGMENT = download.request_segment


@pytest.fixture(autouse=True)
def offline_release(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("A test attempted an unmocked network call")

    monkeypatch.setattr(download, "urlopen", unexpected)
    monkeypatch.setattr(download.subprocess, "run", unexpected)
    monkeypatch.setattr(download.shutil, "which", lambda command: "curl")
    monkeypatch.setattr(download, "RELEASE_FILES", {NAME: (len(CONTENT), MD5)})
    monkeypatch.setattr(download, "FIRST_SEGMENT", 3)
    monkeypatch.setattr(download, "NEXT_SEGMENT", 4)


def fake_transfer(curl, name, size, first, last, target):
    assert (name, size) == (NAME, len(CONTENT))
    target.write_bytes(CONTENT[first:last + 1])


def test_segment_ranges_cover_the_file_exactly():
    assert download.segment_bounds(2) == [(0, 1)]
    assert download.segment_bounds(3) == [(0, 2)]
    assert download.segment_bounds(7) == [(0, 2), (3, 6)]
    assert download.segment_bounds(len(CONTENT)) == [(0, 2), (3, 6), (7, 8)]


def test_range_transfer_retries_wrong_final_header_and_publishes_valid_partial(tmp_path, monkeypatch):
    target = tmp_path / "chunk.segment"
    ranges = iter((b"bytes 1-3/9", b"bytes 0-2/9"))
    calls = []

    def fake_curl(args, **kwargs):
        calls.append(args)
        assert args[args.index("--range") + 1] == "0-2"
        assert args[args.index("--max-filesize") + 1] == "3"
        assert args[args.index("--output") + 1] == str(target.with_suffix(".part"))
        target.with_suffix(".part").write_bytes(b"abc")
        headers = (b"HTTP/1.1 302 Found\r\nContent-Range: bytes 0-2/9\r\n\r\n"
                   b"HTTP/2 206\r\nContent-Range: " + next(ranges) + b"\r\n\r\n")
        return CompletedProcess(args, 0, stdout=headers, stderr=b"")

    monkeypatch.setattr(download.subprocess, "run", fake_curl)
    monkeypatch.setattr(download.time, "sleep", lambda _: None)
    REQUEST_SEGMENT("curl", NAME, len(CONTENT), 0, 2, target)
    assert len(calls) == 2
    assert target.read_bytes() == b"abc"
    assert not target.with_suffix(".part").exists()


def test_resume_reuses_complete_segments_after_interrupted_transfer(tmp_path, monkeypatch, capsys):
    def interrupted(curl, name, size, first, last, target):
        if first == 3:
            raise OSError("Mock interrupted transfer")
        fake_transfer(curl, name, size, first, last, target)

    monkeypatch.setattr(download, "request_segment", interrupted)
    args = [str(tmp_path), "--workers", "1"]
    assert download.main(args) == 1
    staging = tmp_path / ".segments"
    assert (staging / f"{NAME}.0.segment").read_bytes() == b"abc"
    assert (staging / f"{NAME}.7.segment").read_bytes() == b"hi"
    assert not (tmp_path / NAME).exists()

    transferred = []

    def resumed(curl, name, size, first, last, target):
        transferred.append((first, last))
        fake_transfer(curl, name, size, first, last, target)

    monkeypatch.setattr(download, "request_segment", resumed)
    assert download.main(args) == 0
    assert transferred == [(3, 6)]
    assert (tmp_path / NAME).read_bytes() == CONTENT
    assert list(staging.iterdir()) == []
    assert "reusing 2/3 segments" in capsys.readouterr().out


def test_same_size_corrupt_segment_is_quarantined_and_rerun_downloads_fresh_bytes(tmp_path, monkeypatch, capsys):
    staging = tmp_path / ".segments"
    staging.mkdir()
    (staging / f"{NAME}.0.segment").write_bytes(b"bad")
    monkeypatch.setattr(download, "request_segment", fake_transfer)
    assert download.main([str(tmp_path)]) == 1
    assert not list(staging.glob("*.segment"))
    assert len(list(staging.glob("*.segment.*.quarantined"))) == 3
    assert not (tmp_path / NAME).exists()
    assert not (tmp_path / "manifest.json").exists()
    output = capsys.readouterr().out
    assert "assembled bytes failed verification" in output
    assert f"FAILED {NAME}" in output

    assert download.main([str(tmp_path)]) == 0
    assert (tmp_path / NAME).read_bytes() == CONTENT
    assert "reusing 0/3 segments" in capsys.readouterr().out


def test_bad_existing_file_is_quarantined_in_download_mode(tmp_path, monkeypatch, capsys):
    path = tmp_path / NAME
    path.write_bytes(b"corrupt")
    assert download.main([str(tmp_path)]) == 1
    assert not path.exists()
    marked, = tmp_path.glob(f"{NAME}.*.quarantined")
    assert marked.read_bytes() == b"corrupt"
    assert f"Quarantined {NAME}" in capsys.readouterr().out
    monkeypatch.setattr(download, "request_segment", fake_transfer)
    assert download.main([str(tmp_path)]) == 0
    assert path.read_bytes() == CONTENT


def test_verify_only_fails_on_bad_existing_file_without_touching_release(tmp_path, capsys):
    path = tmp_path / NAME
    path.write_bytes(b"corrupt")
    assert download.main([str(tmp_path), "--verify-only"]) == 1
    assert list(tmp_path.iterdir()) == [path]
    assert path.read_bytes() == b"corrupt"
    assert f"FAILED {NAME}" in capsys.readouterr().out


def test_default_verifier_rereads_the_final_filename_before_writing_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "request_segment", fake_transfer)
    verify = download.verify_file
    verified_paths = []

    def change_final_file_before_verifying(path, name, reference):
        verified_paths.append(path)
        if path.name == NAME:
            path.write_bytes(b"invalid!!")
        return verify(path, name, reference)

    monkeypatch.setattr(download, "verify_file", change_final_file_before_verifying)
    assert download.main([str(tmp_path)]) == 1
    assert [path.name for path in verified_paths] == [f"{NAME}.assembling", NAME]
    assert not (tmp_path / "manifest.json").exists()
    assert len(list(tmp_path.glob(f"{NAME}.*.quarantined"))) == 1


def test_verify_only_compares_disk_sha256_against_prior_manifest(tmp_path, capsys):
    release = tmp_path / "release"
    release.mkdir()
    (release / NAME).write_bytes(CONTENT)
    baseline = tmp_path / "prior.json"
    output = tmp_path / "new.json"
    reference = {"doi": download.DOI, "files": {NAME: dict(bytes=len(CONTENT), publisher_md5=MD5, sha256=SHA256)}}
    baseline.write_text(json.dumps(reference), encoding="utf-8")
    args = [str(release), "--verify-only", "--reference-manifest", str(baseline), "--manifest", str(output)]
    assert download.main(args) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["files"][NAME]["sha256"] == SHA256
    previous_result = output.read_bytes()

    reference["files"][NAME]["sha256"] = "0" * 64
    baseline.write_text(json.dumps(reference), encoding="utf-8")
    assert download.main(args) == 1
    assert "differs from manifest SHA-256" in capsys.readouterr().out
    assert (release / NAME).read_bytes() == CONTENT
    assert output.read_bytes() == previous_result


def test_verify_only_rejects_manifest_output_under_release_directory(tmp_path):
    assert download.main([str(tmp_path), "--verify-only", "--manifest", str(tmp_path / "new.json")]) == 1
    assert list(tmp_path.iterdir()) == []


def test_default_download_rejects_using_a_release_filename_for_the_manifest(tmp_path):
    assert download.main([str(tmp_path), "--manifest", str(tmp_path / NAME)]) == 1
    assert list(tmp_path.iterdir()) == []


def test_publisher_check_records_optional_license_date_and_utc_time(tmp_path, monkeypatch):
    release = tmp_path / "release"
    release.mkdir()
    (release / NAME).write_bytes(CONTENT)
    output = tmp_path / "verified.json"
    payload = {"doi": download.DOI, "metadata": {"publication_date": "2025-01-16"},
               "files": [{"key": NAME, "size": len(CONTENT), "checksum": f"md5:{MD5}"}]}

    def publisher(url, timeout):
        assert url == download.API and timeout > 0
        return BytesIO(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(download, "urlopen", publisher)
    assert download.main([str(release), "--verify-only", "--check-publisher", "--manifest", str(output)]) == 0
    manifest = json.loads(output.read_text(encoding="utf-8"))
    assert manifest["license"] is None
    assert manifest["publication_date"] == "2025-01-16"
    assert manifest["publisher_metadata_checked_at_utc"].endswith("+00:00")
    assert download.main([str(release), "--verify-only", "--manifest", str(output)]) == 0
    refreshed = json.loads(output.read_text(encoding="utf-8"))
    assert all(refreshed[key] == manifest[key] for key in download.PUBLISHER_FIELDS)


@pytest.mark.parametrize("wrong", ["size", "checksum", "file_list"])
def test_publisher_check_rejects_any_change_to_pinned_size_md5_or_file_list(tmp_path, monkeypatch, capsys, wrong):
    entry = {"key": NAME, "size": len(CONTENT), "checksum": f"md5:{MD5}"}
    files = [entry]
    if wrong == "size":
        entry["size"] += 1
    elif wrong == "checksum":
        entry["checksum"] = "md5:other"
    else:
        files.append(entry | {"key": "unexpected.bin"})
    payload = {"doi": download.DOI, "files": files}
    monkeypatch.setattr(download, "urlopen", lambda *args, **kwargs: BytesIO(json.dumps(payload).encode()))
    assert download.main([str(tmp_path), "--verify-only", "--check-publisher"]) == 1
    assert "Zenodo record differs from pinned v3" in capsys.readouterr().err
