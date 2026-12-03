"""Load the checked-in project settings and resolve the external data paths."""

import os
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PASS1_CONFIG_FILE = "config/pass1.toml"
SUPERSET_TERMS_FILE = "config/superset_terms.toml"


@dataclass(frozen=True)
class DataPaths:
    root: Path

    @property
    def raw(self) -> Path:
        return self.root / "Failla_Rossetti_v3"

    @property
    def derived(self) -> Path:
        return self.root / "derived"


def load_project(project_root: Path = PROJECT_ROOT) -> dict:
    with (project_root / "config" / "project.toml").open("rb") as stream:
        return tomllib.load(stream)


@dataclass(frozen=True)
class Pass1Config:
    window_start: date
    window_end: date
    sampling_seed: int
    superset_terms: Path
    workers: int
    max_invalid_rows_per_million: int


def load_pass1(project_root: Path = PROJECT_ROOT) -> Pass1Config:
    with (project_root / PASS1_CONFIG_FILE).open("rb") as stream:
        config = tomllib.load(stream)
    terms_file = config["superset_terms"]
    if terms_file != SUPERSET_TERMS_FILE:
        raise ValueError(f"{PASS1_CONFIG_FILE}: superset_terms must point to {SUPERSET_TERMS_FILE}")
    archive = config["archive"]
    workers = config["workers"]
    invalid_limit = config["max_invalid_rows_per_million"]
    if type(workers) is not int or not 1 <= workers <= 6:
        raise ValueError(f"{PASS1_CONFIG_FILE}: workers must be an integer from 1 to 6")
    if type(invalid_limit) is not int or not 0 <= invalid_limit <= 1_000_000:
        raise ValueError(f"{PASS1_CONFIG_FILE}: max_invalid_rows_per_million must be from 0 to 1000000")
    return Pass1Config(archive["start_date"], archive["end_date"],
                       config["seeds"]["sampling"], project_root / terms_file, workers, invalid_limit)


def load_paths(project_root: Path = PROJECT_ROOT) -> DataPaths:
    root = os.environ.get("WTAD_DATA_ROOT")
    if not root:
        local = project_root / "config" / "paths.local.toml"
        if local.is_file():
            with local.open("rb") as stream:
                root = tomllib.load(stream).get("paths", {}).get("data_root")
    if not isinstance(root, str) or not root.strip():
        raise ValueError("Set WTAD_DATA_ROOT or set paths.data_root in config/paths.local.toml.")
    path = Path(root).expanduser()
    if not path.is_absolute():
        path = project_root / path
    return DataPaths(path.resolve())
