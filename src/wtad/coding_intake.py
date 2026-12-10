"""Validate spreadsheet returns and publish the canonical private coding files."""

from collections import Counter
import codecs
import csv
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory, mkdtemp

from .coding_roster import (INTAKE_STAGES, assignments, check_assignment, inbox, issued_sheet, legacy_names,
                            load_roster, private_path, read_issued_sheet, return_candidates, sheet_name)
from .config import load_paths
from .intake_xlsx import read_xlsx
from .pass1_state import read_json, run_lock
from .private_paths import coding_paths

DELIMITERS = {",": "comma", ";": "semicolon", "\t": "tab"}
EXTENSIONS = {".csv", ".tsv", ".txt", ".xlsx"}
PROBLEM_FIELDS = ("display_id", "problem_type", "raw_label")


def _raise(error):
    raise error


def _matches(path, stage, topic):
    if path.suffix.casefold() not in EXTENSIONS or path.stem.casefold().endswith(".problems"):
        return False
    tokens = "_" + "_".join(re.findall(r"[a-z0-9]+", path.stem.casefold())) + "_"
    stage_token = rf"_{stage}_" + (r"(?!reliability_)" if stage == "dev" else "")
    return f"_{topic}_" in tokens and re.search(stage_token, tokens) is not None


def _files(folder):
    for directory, subfolders, files in folder.walk(on_error=_raise):
        subfolders[:] = [name for name in subfolders if name.casefold() != "_raw"]
        for name in files:
            path = directory / name
            if path.suffix.casefold() in EXTENSIONS and path.is_file():
                yield path


def _header(value):
    return re.sub(r"[\s_]+", "", value).casefold()


def _read_delimited(path, required):
    raw = path.read_bytes()
    try:
        contents = raw.decode("utf-8-sig")
        encoding = "utf-8-sig" if raw.startswith(codecs.BOM_UTF8) else "utf-8"
    except UnicodeDecodeError:
        encoding = "utf-16" if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "cp1252"
        contents = raw.decode(encoding)
    header = next((line for line in StringIO(contents, newline="") if line.strip()), "")
    # Sniff the header independently so evidence and irregular data rows cannot determine the delimiter.
    matches = {delimiter: len(required.intersection(map(_header, next(csv.reader([header], delimiter=delimiter)))))
               for delimiter in DELIMITERS}
    delimiter = max(matches, key=matches.get)
    if not matches[delimiter] or list(matches.values()).count(matches[delimiter]) > 1:
        try:
            delimiter = csv.Sniffer().sniff(header, delimiters="".join(DELIMITERS)).delimiter
        except csv.Error:
            pass
    rows = list(csv.reader(StringIO(contents, newline=""), delimiter=delimiter, strict=True))
    return [row for row in rows if row], encoding, DELIMITERS[delimiter]


def _assignment(paths, source, person, role, stage, topic, names):
    if stage == "topicality":
        directory = source.derived / "coding_sheets"
        old = paths.derived / "coding_returns"
        legacy = f"topicality_{topic}"
        aliases = (f"{legacy}.completed.csv", f"{legacy}.csv")
        fields = ("display_id", "text", "topical_yes_no")
        choices = {"topical_yes_no": ("yes", "no")}
    else:
        if stage == "rq2":
            from .rq2 import SHEET_FIELDS, VARIABLES, directories

            directory, keys = directories(paths, topic)
            choices = VARIABLES
        else:
            from .stance_eval import LABELS
            from .stance_sheets import SHEET_FIELDS, directories

            directory, keys = directories(paths, stage, topic)
            choices = {"label": LABELS}
        fields = SHEET_FIELDS
        old = directory
        aliases = legacy_names(role)
        if (keys / "sample.json").is_file():
            check_assignment(read_json(private_path(keys / "sample.json")), names)
    template = issued_sheet(paths, person, stage, topic, directory, aliases[1])
    return template, fields, choices, aliases, old


def _problem(reason, display_id="", raw_label=""):
    return dict(zip(PROBLEM_FIELDS, (display_id, reason, raw_label), strict=True))


def _validate(header, rows, issued, choices, fields):
    names = [_header(value) for value in header]
    labels = {field: {value.casefold(): value for value in allowed} for field, allowed in choices.items()}
    required = ("display_id", *labels)
    problems = []
    for field in fields:
        occurrences = names.count(_header(field))
        if occurrences > 1:
            problems.append(_problem(f"duplicate_header:{field}"))
        elif occurrences == 0 and field in required:
            problems.append(_problem(f"missing_header:{field}"))
    counts = {field: Counter() for field in labels}
    if problems:
        return [], problems, counts, 0

    index = {field: names.index(_header(field)) for field in fields if _header(field) in names}
    originals = {row["display_id"]: row for row in issued}
    evidence = [field for field in ("text", "actor_text", "target_text") if field in index]
    seen, resolved = set(), {}
    changed = 0
    for row in rows:
        values = {field: (row[i] if i < len(row) else "") for field, i in index.items()}
        display_id = values["display_id"]
        raw_label = values[next(iter(choices))] if len(choices) == 1 else ""
        if display_id in seen:
            problems.append(_problem("duplicate_id", display_id, raw_label))
        seen.add(display_id)
        original = originals.get(display_id)
        if original is None:
            problems.append(_problem("extra_id", display_id, raw_label))
        elif any(values[field] != original[field] for field in evidence):
            changed += 1
        if len(row) > len(header) and any(row[len(header):]):
            problems.append(_problem("unexpected_cells", display_id))
        normalized = {}
        for field, allowed in labels.items():
            raw = values[field]
            trimmed = re.sub(r"^[\s'\"‘’“”]+|[\s'\"‘’“”]+$", "", raw).casefold()
            label = allowed.get(trimmed)
            if label is None:
                reason = "blank_label" if not trimmed else "unknown_label"
                problems.append(_problem(reason if len(choices) == 1 else f"{reason}:{field}", display_id, raw))
            else:
                normalized[field] = label
                counts[field][label] += 1
        if original is not None:
            if "notes" in values:
                normalized["notes"] = values["notes"]
            resolved[display_id] = original | normalized
    problems.extend(_problem("missing_id", display_id) for display_id in originals if display_id not in seen)
    return ([] if problems else [resolved[row["display_id"]] for row in issued]), problems, counts, changed


def _publish(folder, output, fields, rows, *, raw=None, previous_problems=None):
    from .pass2_sheets import write_csv

    with TemporaryDirectory(dir=folder, prefix=".intake-") as scratch:
        staged = Path(scratch) / "output.tmp"
        write_csv(staged, fields, rows, encoding="utf-8")
        if raw is None and output.is_file() and output.read_bytes() == staged.read_bytes():
            return
        previous = [path for path in (raw, previous_problems) if path is not None and path.is_file()]
        moved = []
        try:
            if previous:
                history = private_path(folder / "_raw")
                if history.resolve() != folder.resolve() / "_raw":
                    raise ValueError("The _raw archive must be inside the private inbox")
                history.mkdir(exist_ok=True)
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
                backup = Path(mkdtemp(prefix=f"{stamp}-", dir=history))
                for path in previous:
                    destination = backup / path.name
                    path.rename(destination)
                    moved.append((path, destination))
            if output.exists():
                raise FileExistsError(f"Intake output already exists: {output}")
            staged.rename(output)
        except OSError:
            for path, destination in reversed(moved):
                if not path.exists():
                    destination.rename(path)
            raise


def _process(folder, raw, person, stage, topic, template, fields, choices):
    stem = sheet_name(person, stage, topic).removesuffix(".csv")
    completed = private_path(folder / f"{stem}.completed.csv")
    diagnostics = private_path(folder / f"{stem}.problems.csv")
    active = folder.resolve()
    resolved = raw.resolve()
    if not resolved.is_relative_to(active) or resolved.is_relative_to(active / "_raw"):
        raise ValueError("A return must be inside the active private inbox")
    issued = read_issued_sheet(template, fields, choices)
    encoding = delimiter = "unknown"
    rows = []
    try:
        if raw.suffix.casefold() == ".xlsx":
            encoding, delimiter = "xlsx", "n/a"
            table = read_xlsx(raw)
        else:
            table, encoding, delimiter = _read_delimited(raw, {_header(field) for field in ("display_id", *choices)})
    except (UnicodeError, csv.Error, ValueError) as error:
        problem = "unreadable_xlsx" if encoding == "xlsx" else "unreadable_delimited_file"
        problems = [_problem(problem)]
        detail = str(error) if encoding == "xlsx" else "Unreadable delimited return. Request a CSV UTF-8 export."
        counts, changed = {}, 0
    else:
        header, *rows = table or [[]]
        output, problems, counts, changed = _validate(header, rows, issued, choices, fields)
        detail = ""
    if problems:
        _publish(folder, diagnostics, PROBLEM_FIELDS, problems, previous_problems=diagnostics)
        summary = Counter(problem["problem_type"] for problem in problems)
        status = " ".join(f"{reason}={count}" for reason, count in sorted(summary.items()))
        if detail:
            status += f" {detail}"
        destination = diagnostics
    else:
        destination = completed
        canonical = (raw == completed and encoding == "utf-8" and delimiter == "comma"
                     and tuple(header) == fields and rows == [[row[field] for field in fields] for row in output])
        status = "already canonical" if canonical else "canonicalized"
        if not canonical:
            _publish(folder, completed, fields, output, raw=raw, previous_problems=diagnostics)
    label_counts = ",".join(f"{label if len(choices) == 1 else f'{field}:{label}'}={counts.get(field, {}).get(label, 0)}"
                            for field, allowed in choices.items() for label in allowed)
    print(f"{stage} {topic} rows={len(rows)} encoding={encoding} delimiter={delimiter} labels={label_counts} "
          f"unresolved={len(problems)} text-changed={changed} {status} {destination}")
    return not problems


def _check_candidates(candidates, folder, stage, topic):
    if len(candidates) > 1:
        filenames = ", ".join(str(path.relative_to(folder)) if path.is_relative_to(folder) else path.name
                              for path in candidates)
        raise ValueError(f"Multiple coding returns for {stage} {topic}: {filenames}")


def run_cli(person, stage=None, topic=None):
    from .pass2_text import TOPICS

    roster = load_roster()
    selected = [(kind, role, name, names) for kind in INTAKE_STAGES if stage in (None, kind)
                for names in (assignments(kind, roster),) for role, name in names.items()
                if name.casefold() == person.strip().casefold()]
    if not selected:
        raise ValueError("No intake assignments match the requested person and stage")
    source = load_paths()
    paths = coding_paths(source)
    folder = inbox(paths, selected[0][2])
    pending = []
    claimed = set()
    failed = False
    with run_lock(folder):
        files = sorted(_files(folder), key=lambda path: str(path).casefold())
        for kind, role, name, names in selected:
            for subject in (topic,) if topic else TOPICS:
                candidates = [path for path in files if _matches(path, kind, subject)]
                _check_candidates(candidates, folder, kind, subject)
                template, fields, choices, aliases, old = _assignment(paths, source, name, role, kind, subject, names)
                if candidates:
                    named, legacy = return_candidates(paths, name, kind, subject, aliases, old, fields=choices)
                    all_returns = list(dict.fromkeys((*candidates, *named, *legacy)))
                    _check_candidates(all_returns, folder, kind, subject)
                if template is None and not (candidates or (stage and topic)):
                    continue
                if template is None or not candidates:
                    issue = "Missing issued sheet" if template is None else "Missing coding return"
                    print(f"{kind} {subject} {issue}")
                    failed = True
                    continue
                if candidates[0] in claimed:
                    raise ValueError(f"A return matches multiple assignments: {candidates[0].name}")
                claimed.add(candidates[0])
                pending.append((candidates[0], name, kind, subject, template, fields, choices))
        if not pending and not failed:
            raise ValueError("No issued intake assignments found for the requested selection")
        for job in pending:
            if not _process(folder, *job):
                failed = True
    return int(failed)
