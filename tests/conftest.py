import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
from uuid import uuid4

import pytest

from tests.fixture.generate import fixture_rows, group_rows, write_fixture


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    config.addinivalue_line("markers", "inherit_wtad_env: allow inherited WTAD_* variables for this test")
    # Pytest's default directory name depends on the username, which two Windows
    # identities can share. Give each session its own directory first.
    if config.option.basetemp is None:
        base = Path(tempfile.gettempdir()) / f"wtad-pytest-{uuid4().hex}"
        base.mkdir()
        config.option.basetemp = str(base / "session")
        config.add_cleanup(lambda: shutil.rmtree(base))


@pytest.fixture(autouse=True)
def isolate_wtad_environment(monkeypatch, request):
    if request.node.get_closest_marker("inherit_wtad_env"):
        return
    for name in list(os.environ):
        if name.startswith("WTAD_"):
            monkeypatch.delenv(name)


@pytest.fixture
def fixture_files(tmp_path):
    return write_fixture(tmp_path)


@pytest.fixture
def rows(fixture_files):
    names = [name for group in group_rows(fixture_rows()).values() for name, _ in group]
    archive, _ = fixture_files
    with tarfile.open(archive, "r|gz") as tar:
        records = [json.loads(line) for member in tar if member.isfile() for line in tar.extractfile(member)]
    return dict(zip(names, records, strict=True))
