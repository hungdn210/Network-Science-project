"""Build private, per-person handoff folders from the existing coding samples."""

from collections import defaultdict
from filecmp import cmp
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from .coding_roster import (CODERS, LEGACY, assignments, check_assignment, has_labels, inbox, load_roster,
                            private_path, sheet_name, supersede)
from .config import PROJECT_ROOT, load_paths
from .pass1_state import read_json, run_lock
from .pass2_tables import LAYERS
from .pass2_text import TOPICS
from .private_paths import coding_paths
from .rq2 import VARIABLES
from .stance_eval import LABELS


def _collect(paths, source, roster, require_initial):
    files = defaultdict(dict)
    stages = defaultdict(set)

    def add(person, stage, path, name):
        files[person][name] = private_path(path)
        stages[person].add(stage)

    for kinds, folders in (("stance_keys", "stance_sheets"), ("rq2_keys", "rq2_sheets")):
        pattern = "*/*/sample.json" if kinds == "stance_keys" else "*/sample.json"
        for sample in sorted((paths.derived / kinds).glob(pattern)):
            topic = sample.parent.name
            stage = sample.parent.parent.name if kinds == "stance_keys" else "rq2"
            if topic not in TOPICS or (stage not in {"pilot", "dev_reliability", "dev", "heldout", "rq2"}
                                      and not stage.startswith("verify_")):
                continue
            names = assignments(stage, roster)
            manifest = read_json(private_path(sample))
            check_assignment(manifest, names)
            directory = paths.derived / folders / sample.parent.relative_to(paths.derived / kinds)
            for role, person in names.items():
                name = sheet_name(person, stage, topic)
                path = directory / (name if "coder_names" in manifest else f"{LEGACY[role]}.csv")
                if has_labels(path, VARIABLES if stage == "rq2" else ("label",)):
                    raise ValueError(f"Outboxes require the original blank template: {path}")
                add(person, stage, path, name)

    for person, stage, path, name in source_handoffs(source, roster, require_initial=require_initial):
        if stage == "topicality" and has_labels(path, ("topical_yes_no",)):
            raise ValueError(f"Outboxes require the original blank template: {path}")
        add(person, stage, path, name)
    if require_initial:
        for stage in ("pilot", "dev_reliability", "dev", "topicality"):
            for person in assignments(stage, roster).values():
                for topic in TOPICS:
                    if (name := sheet_name(person, stage, topic)) not in files[person]:
                        raise FileNotFoundError(f"Missing template for {name}")
    return files, stages


def source_handoffs(source, roster, *, require_initial=False):
    """Resolve the archive-side templates and traces copied into outboxes."""
    person = roster["topicality"][CODERS[0]]
    reviewer = roster["hand_traces"][CODERS[0]]
    directory = source.derived / "coding_sheets"
    try:
        entries = list(directory.iterdir())
    except FileNotFoundError:
        entries = []
    for topic in TOPICS:
        name = sheet_name(person, "topicality", topic)
        candidates = [path for path in entries if path.match(f"*__topicality__{topic}__fill_column_topical_yes_no.csv")
                      or path.match(f"topicality_{topic}.csv")]
        if candidates:
            path = directory / name if (directory / name).is_file() else candidates[0]
            if len(candidates) > 1 and path.name != name:
                raise ValueError(f"Multiple original topicality templates for {topic} in {directory}")
            yield person, "topicality", path, name
        for layer in LAYERS:
            name = f"hand_trace_{topic}_{layer}.csv"
            path = directory / name
            if path.is_file():
                yield reviewer, "hand_traces", path, name
            elif require_initial:
                raise FileNotFoundError(f"Missing hand trace: {path}")
    if (path := directory / "repost_text_mismatches.csv").is_file():
        yield reviewer, "hand_traces", path, path.name


def _instructions(person, stages):
    lines = [f"These coding files are for {person}."]
    stance_stages = stages - {"topicality", "hand_traces", "rq2"}
    if stance_stages:
        lines.append(f"Use codebook_v0.md and fill label on every stance row with {', '.join(LABELS)}.")
        deadlines = []
        if "pilot" in stages:
            deadlines.append("Pilot is due Friday 4 December at 20:00")
        development = [name for stage, name in (("dev_reliability", "development reliability"),
                                                ("dev", "development training")) if stage in stages]
        if development:
            subject = " and ".join(development).capitalize()
            verb = "are" if len(development) == 2 else "is"
            deadlines.append(f"{subject} {verb} due Sunday 6 December at 22:00")
        if "heldout" in stages:
            deadlines.append("Held-out coding is due Wednesday 16 December")
        if deadlines:
            lines.append(". ".join(deadlines) + ".")
    if "topicality" in stages:
        lines.append("Use dictionaries.md to fill topical_yes_no with yes or no on each audit row by Saturday 12 December.")
    if "hand_traces" in stages:
        lines.append("Review the hand traces against data_contract.md and keep a private note of any discrepancies.")
    if "rq2" in stages:
        lines.append("Use rq2_codebook_v0.md. Fill position, hostility and context_sufficient by Friday 18 December.")
        lines.append(". ".join(f"For {field} use {', '.join(values)}" for field, values in VARIABLES.items()) + ".")
    lines.extend([
        "Code independently, do not discuss your judgments, and do not change them after submitting.",
        "Keep evidence, identifiers and labels in approved private storage. Share your returns only with the analyst.",
        "Keep the CSV names, columns and display IDs.",
        f"Send the completed CSVs back to Harry through the private channel he used. Harry files them in derived/inbox/{person.lower()}/.",
    ])
    return "\n".join(lines) + "\n"


def build_outboxes(paths, source, *, project=PROJECT_ROOT, require_initial=False):
    roster = load_roster(project)
    people = {name for names in roster.values() for name in names.values()}
    outbox = private_path(paths.derived / "outbox", project)
    with run_lock(outbox):
        files, stages = _collect(paths, source, roster, require_initial)
        with TemporaryDirectory(prefix="handoff-", dir=outbox) as directory:
            scratch = Path(directory)
            for person in sorted(people):
                private_path(inbox(paths, person), project).mkdir(parents=True, exist_ok=True)
                if person not in files:
                    continue
                folder = scratch / person.lower()
                folder.mkdir()
                for name, path in files[person].items():
                    copyfile(path, folder / name)
                books = []
                if stages[person] - {"topicality", "hand_traces", "rq2"}:
                    books.append("codebook_v0.md")
                if "rq2" in stages[person]:
                    books.append("rq2_codebook_v0.md")
                if "topicality" in stages[person]:
                    books.append("dictionaries.md")
                if "hand_traces" in stages[person]:
                    books.append("data_contract.md")
                if person != roster["hand_traces"][CODERS[0]]:
                    books.append("TEAM_GUIDE_NICOLA_CLAUDIO.md")
                for book in books:
                    copyfile(project / "docs" / book, folder / book)
                (folder / f"README_{person.upper()}.txt").write_text(_instructions(person, stages[person]),
                                                                     encoding="utf-8")
            staged = {path.name: path for path in scratch.iterdir()}
            previous = {path.name: private_path(path, project) for path in outbox.iterdir()
                        if path.is_dir() and (path.name in staged
                                              or (path / f"README_{path.name.upper()}.txt").is_file())}
            for name in previous.keys() & staged.keys():
                current, new = previous[name], staged[name]
                if {path.name for path in current.iterdir()} == {path.name for path in new.iterdir()} and all(
                        cmp(path, current / path.name, shallow=False) for path in new.iterdir()):
                    del previous[name], staged[name]
            supersede(outbox, previous.values())
            for name, folder in staged.items():
                folder.replace(outbox / name)
    for person in sorted(files):
        print(f"{person}: {len(files[person])} CSV files in {outbox / person.lower()}")


def run_cli(require_initial):
    source = load_paths()
    build_outboxes(coding_paths(source), source, require_initial=require_initial)
