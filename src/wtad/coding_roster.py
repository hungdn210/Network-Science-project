"""Resolve coding roles and private handoff filenames."""

import csv
from pathlib import Path, PureWindowsPath
import re
from tempfile import mkdtemp
import tomllib
import warnings

from .config import PROJECT_ROOT

CODERS = ("coder_A", "coder_B")
LEGACY = dict(zip(CODERS, ("harry", "teammate"), strict=True))
STAGES = dict.fromkeys(("pilot", "dev_reliability", "heldout", "rq2"), CODERS) | {
    "dev_training": CODERS[:1], "topicality": CODERS[:1], "hand_traces": CODERS[:1],
}
COLUMNS = {"rq2": "position_hostility_context_sufficient", "topicality": "topical_yes_no"}
INTAKE_STAGES = ("pilot", "dev_reliability", "dev", "topicality", "heldout", "rq2")


def load_roster(project=PROJECT_ROOT):
    with (project / "config/coders.toml").open("rb") as stream:
        roster = tomllib.load(stream)
    if roster.keys() != STAGES.keys():
        raise ValueError("config/coders.toml must define every coding stage")
    people = {}
    for stage, roles in STAGES.items():
        names = roster[stage]
        if not isinstance(names, dict) or names.keys() != set(roles) or any(
                not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,39}", name)
                or PureWindowsPath(name).is_reserved() for name in names.values()):
            raise ValueError(f"Invalid coder roles or person names for {stage} in config/coders.toml")
        for role in roles:
            name = names[role]
            names[role] = people.setdefault(name.lower(), name)
        if len(set(names.values())) != len(roles):
            raise ValueError(f"{stage} requires different people for coder_A and coder_B")
    return roster


def assignments(stage, roster):
    """Map sheet stages to the roster, including supplementary held-out batches."""
    return roster["dev_training" if stage == "dev" else "heldout" if stage.startswith("verify_") else stage]


def sheet_name(person, stage, topic):
    return f"{person.upper()}__{stage}__{topic}__fill_column_{COLUMNS.get(stage, 'label')}.csv"


def private_path(path, project=PROJECT_ROOT):
    resolved = path.resolve()
    if resolved.is_relative_to(PROJECT_ROOT) or resolved.is_relative_to(project.resolve()):
        raise ValueError(f"Coding files require private storage outside the repository: {path}")
    return path


def inbox(paths, person):
    return private_path(paths.derived / "inbox" / person.lower())


def issued_sheet(paths, person, stage, topic, directory, legacy_name):
    name = sheet_name(person, stage, topic)
    candidates = (directory / name, paths.derived / "outbox" / person.lower() / name, directory / legacy_name)
    return next((private_path(path) for path in candidates if path.is_file()), None)


def read_issued_sheet(path, fields, labels):
    try:
        with private_path(path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if tuple(reader.fieldnames or ()) != fields:
                raise ValueError("The issued sheet has unexpected columns")
            rows = list(reader)
    except (UnicodeError, csv.Error):
        raise ValueError("The issued sheet is unreadable") from None
    if (any(None in row or None in row.values() or not row["display_id"]
            or any(row[field].strip() for field in labels) for row in rows)
            or len({row["display_id"] for row in rows}) != len(rows)):
        raise ValueError("The issued sheet must be the original blank template with unique display IDs")
    return rows


def key_path(directory, role):
    path = directory / f"{role}_key.csv"
    return path if path.is_file() else directory / f"{LEGACY[role]}_key.csv"


def check_assignment(record, names):
    if record.get("coder_names", names) != names:
        raise ValueError("The coding roster differs from the saved assignment. Restore the roster or reissue the blank sheets.")


def has_labels(path, fields):
    with private_path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        return not set(fields) <= set(rows.fieldnames or ()) or any(
            any((row.get(field) or "").strip() for field in fields) for row in rows)


def return_candidates(paths, person, stage, topic, aliases=(), old_directory=None, *, fields=("label",)):
    folder = inbox(paths, person)
    name = sheet_name(person, stage, topic)
    completed = name.removesuffix(".csv") + ".completed.csv"
    stage_folder = folder / stage / topic
    named = [folder / name, folder / completed, stage_folder / name, stage_folder / completed]
    legacy = [directory / candidate for directory in (stage_folder, folder) for candidate in aliases]
    if old_directory is not None:
        legacy.extend(path for candidate in aliases if (path := old_directory / candidate).is_file()
                      and (path.name.endswith(".completed.csv") or has_labels(path, fields)))
    return tuple([private_path(path) for path in group if path.is_file()] for group in (named, legacy))


def return_path(paths, person, stage, topic, aliases=(), old_directory=None, *, fields=("label",),
                required=True, warn=True):
    folder = inbox(paths, person)
    name = sheet_name(person, stage, topic)
    named, legacy = return_candidates(paths, person, stage, topic, aliases, old_directory, fields=fields)
    found = named + legacy
    if len(found) > 1:
        raise ValueError(f"Multiple coding returns for {stage} {topic} in {folder}")
    if found:
        if warn and found[0] in legacy:
            role = next((role for role in CODERS if found[0].name in legacy_names(role)), CODERS[0])
            warnings.warn(f"Legacy return {found[0].name} for {stage} {topic}; assigned to {role} ({person}).",
                          UserWarning, stacklevel=2)
        return found[0]
    if required:
        raise FileNotFoundError(f"Missing coding return: {folder / name}")
    return None


def legacy_names(role):
    return (f"{LEGACY[role]}.completed.csv", f"{LEGACY[role]}.csv")


def supersede(directory, files, *, batch=None):
    files = list(files)
    if files:
        history = private_path(directory / "_superseded")
        history.mkdir(exist_ok=True)
        backup = history / batch if batch else Path(mkdtemp(prefix="batch-", dir=history))
        backup.mkdir(exist_ok=True)
        for path in files:
            private_path(path).replace(backup / path.name)
