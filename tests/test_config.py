from datetime import date

import pytest

from wtad.config import load_paths, load_project


def test_project_settings_expose_toml_dates_layers_and_provisional_thresholds():
    project = load_project()
    assert project["archive"]["event_date"] == date(2023, 10, 7)
    assert project["archive"]["layers"] == ["repost", "reply", "quote"]
    assert project["thresholds"]["status"] == "provisional"


def test_data_root_environment_takes_precedence_over_local_config(tmp_path, monkeypatch):
    config = tmp_path / "config"
    config.mkdir()
    (config / "paths.local.toml").write_text('[paths]\ndata_root = "local"\n', encoding="utf-8")
    monkeypatch.delenv("WTAD_DATA_ROOT", raising=False)
    assert load_paths(tmp_path).root == tmp_path / "local"
    monkeypatch.setenv("WTAD_DATA_ROOT", str(tmp_path / "external"))
    paths = load_paths(tmp_path)
    assert paths.raw == tmp_path / "external" / "Failla_Rossetti_v3"
    assert paths.derived == tmp_path / "external" / "derived"


def test_missing_data_root_raises_a_configuration_error(tmp_path, monkeypatch):
    monkeypatch.delenv("WTAD_DATA_ROOT", raising=False)
    with pytest.raises(ValueError, match="WTAD_DATA_ROOT"):
        load_paths(tmp_path)
