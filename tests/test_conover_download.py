import hashlib
from io import BytesIO
import json

import pytest

from scripts import download_conover as downloader


FILE = "tiny.zip"
CONTENT = b"test Conover release"
MD5 = hashlib.md5(CONTENT, usedforsecurity=False).hexdigest()


@pytest.fixture(autouse=True)
def offline_release(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("The Conover verifier attempted an unmocked network call")

    monkeypatch.setattr(downloader, "urlopen", unexpected)
    monkeypatch.setattr(downloader, "DATA_DIRECTORY", tmp_path)
    monkeypatch.setattr(downloader, "RELEASE_FILES", {FILE: (len(CONTENT), MD5)})


def test_verify_only_accepts_pinned_bytes_and_rejects_same_size_corruption(tmp_path, capsys):
    source = tmp_path / FILE
    source.write_bytes(CONTENT)
    assert downloader.main(["--verify-only"]) == 0
    assert hashlib.sha256(CONTENT).hexdigest() in capsys.readouterr().out

    corrupt = CONTENT.upper()
    source.write_bytes(corrupt)
    with pytest.raises(SystemExit) as error:
        downloader.main(["--verify-only"])
    assert error.value.code == 1
    assert "MD5" in capsys.readouterr().err
    assert source.read_bytes() == corrupt
    assert list(tmp_path.iterdir()) == [source]


def test_metadata_pins_and_download_verification(tmp_path, monkeypatch, capsys):
    record = {"doi": downloader.DOI, "files": [{"key": FILE, "size": len(CONTENT), "checksum": f"md5:{MD5}"}]}
    data_url = f"{downloader.RECORD_API}/files/{FILE}/content"
    responses = {downloader.RECORD_API: json.dumps(record).encode(), data_url: CONTENT.upper()}
    monkeypatch.setattr(downloader, "urlopen", lambda url, **kwargs: BytesIO(responses[url]))

    with pytest.raises(SystemExit) as error:
        downloader.main([])
    assert error.value.code == 1
    assert "MD5" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())

    responses[data_url] = CONTENT
    assert downloader.main([]) == 0
    assert (tmp_path / FILE).read_bytes() == CONTENT

    record["files"][0]["size"] += 1
    responses[downloader.RECORD_API] = json.dumps(record).encode()
    with pytest.raises(SystemExit) as error:
        downloader.main([])
    assert error.value.code == 1
    assert "differ from the pinned release" in capsys.readouterr().err
