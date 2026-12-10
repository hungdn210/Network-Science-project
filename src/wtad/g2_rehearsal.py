"""Run the blinded G2 workflow in disposable private storage."""

from contextlib import contextmanager, redirect_stdout
import csv
from hashlib import file_digest, sha256
from io import StringIO
import json
import os
from pathlib import Path
from random import Random
import re
import shutil
from stat import S_ISDIR, S_ISREG
import subprocess
import sys
from time import perf_counter

from .analysis_freeze import G2_TOPICS, has_frozen_marker, require_g2_freeze
from .coding_roster import CODERS, LEGACY, assignments, check_assignment, issued_sheet, key_path, load_roster, sheet_name
from .config import DataPaths, PROJECT_ROOT, load_project
from .private_paths import coding_paths


STAGES = ("pilot", "dev", "dev_reliability")
CODING_TREES = ("inbox", "outbox", "stance_sheets", "stance_keys", "coding_sheets", "coding_keys",
                "diagnostics", "manifests")
FREEZE_DATE = "2026-12-07"
DECISION_DATE = "2026-12-08"
AGREEMENT_PROBABILITY = 0.99
SYNTHETIC_LABELS = ("A", "B", "neutral")
NEUTRAL_TEXTS = ("the the the", "and and and", "the and the and")
EXCLUDED_TOKENS = re.compile(r"(?<!\w)(?:[#@]+[\w.-]+|(?:https?://|www\.)\S+)", re.IGNORECASE)
DECISION = re.compile(r"G2 (PRIMARY|REPLICATION|FOLLOW_ONLY) (israel_palestine|russia_ukraine) " + DECISION_DATE)
CHILD = (
    "import sys; sys.path.insert(0, 'src'); "
    "from wtad.g2_rehearsal import run_disposable; raise SystemExit(run_disposable(sys.argv[1]))"
)


class RehearsalError(RuntimeError):
    """A diagnostic safe to include in the rehearsal transcript."""


def _linked(path):
    return path.is_symlink() or path.is_junction()


def _overlap(left, right):
    return left.is_relative_to(right) or right.is_relative_to(left)


def _inside_git(path):
    return any(os.path.lexists(parent / ".git") or (
        (parent / "HEAD").is_file() and (parent / "objects").is_dir() and (parent / "refs").is_dir())
        for parent in (path, *path.parents))


def _workspace_path(workspace, source, coding):
    if _linked(workspace):
        raise RehearsalError("The workspace must be an ordinary directory.")
    workspace = workspace.resolve()
    if any(_overlap(workspace, root) for root in (PROJECT_ROOT, source, coding)):
        raise RehearsalError("The workspace must be disjoint from the checkout, archive, and original coding root.")
    if _inside_git(workspace):
        raise RehearsalError("The workspace must be outside every Git repository.")
    if workspace.exists() and (not workspace.is_dir() or any(workspace.iterdir())):
        raise RehearsalError("The workspace must be empty or absent.")
    return workspace


def _git_environment():
    return {name: value for name, value in os.environ.items() if not name.upper().startswith("GIT_")}


def _digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _relative_error_path(error, roots):
    if isinstance(error, OSError) and error.filename is not None:
        path = Path(os.fsdecode(error.filename))
        for root in roots:
            if root is not None and path.is_relative_to(root):
                return path.relative_to(root).as_posix()


@contextmanager
def _reading(path, root):
    try:
        for ancestor in (path, *path.parents):
            if ancestor == root:
                break
            if _linked(ancestor):
                raise RehearsalError(f"Linked scoped path {ancestor.relative_to(root).as_posix()}.")
        yield
    except OSError as error:
        relative = _relative_error_path(error, (root,)) or path.relative_to(root).as_posix()
        raise RehearsalError(f"Cannot read scoped path {relative}. Check file or directory access.") from None


def _repo_hashes():
    result = subprocess.run(
        ["git", "-c", f"safe.directory={PROJECT_ROOT.as_posix()}", "-C", str(PROJECT_ROOT),
         "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        env=_git_environment(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
    )
    snapshot = {}
    for name in sorted(set(result.stdout.decode("utf-8").split("\0")) - {""}):
        path = PROJECT_ROOT / name
        with _reading(path, PROJECT_ROOT):
            snapshot[name] = _digest(path) if path.is_file() else None
    return snapshot


def _source_files(source, *, separate_coding):
    from .analysis_inputs import retained_interface_paths
    from .coding_outboxes import source_handoffs
    from .follow_index import FOLLOW_DIRECTORY, INDEX_DIRECTORY, INDEX_MANIFEST
    from .pass1_state import read_json
    from .stance_sheets import authored_text_chunks, authored_text_manifest

    yield from dict.fromkeys(path for topic in G2_TOPICS for path in retained_interface_paths(source, topic))
    yield source.derived / FOLLOW_DIRECTORY / INDEX_DIRECTORY / INDEX_MANIFEST

    manifest = authored_text_manifest(source)
    yield manifest
    with _reading(manifest, source.root):
        if manifest.is_file():
            try:
                chunks = list(authored_text_chunks(manifest, read_json(manifest)))
            except (KeyError, TypeError, ValueError):
                relative = manifest.relative_to(source.root).as_posix()
                raise RehearsalError(f"Invalid authored-text manifest at {relative}.") from None
        else:
            chunks = []
    yield from (path for path, _ in chunks)

    if separate_coding:
        with _reading(source.derived / "coding_sheets", source.root):
            handoffs = list(source_handoffs(source, load_roster()))
        yield from (path for _, _, path, _ in handoffs)


def _input_hashes(paths, *, files=(), coding=False):
    with _reading(paths.derived, paths.root):
        if not paths.derived.is_dir():
            raise RehearsalError("Missing input directory derived.")

    snapshot = {}

    def record(path, tree=False):
        relative = path.relative_to(paths.root).as_posix()
        with _reading(path, paths.root):
            try:
                mode = path.stat().st_mode
            except FileNotFoundError:
                return
            if S_ISREG(mode):
                snapshot[relative] = _digest(path)
            elif tree and S_ISDIR(mode):
                snapshot[relative] = None
                for child in path.iterdir():
                    record(child, tree=True)
            else:
                raise RehearsalError(f"Expected a regular file at scoped path {relative}.")

    for path in files:
        record(path)
    if coding:
        for name in CODING_TREES:
            record(paths.derived / name, tree=True)
    return snapshot


def _original_hashes(source, original):
    separate = source.root != original.root
    snapshots = {"source": _input_hashes(source, files=_source_files(source, separate_coding=separate),
                                         coding=not separate), "repository": _repo_hashes()}
    if separate:
        snapshots["original coding root"] = _input_hashes(original, coding=True)
    return snapshots


def _copy_inputs(original, destination):
    """Copy issued templates and binding files. Start with fresh returns and model state."""
    from .pass1_state import read_json

    roster = load_roster()
    (destination.derived / "inbox").mkdir(parents=True)
    for topic in G2_TOPICS:
        for stage in STAGES:
            relative = Path(stage, topic)
            source_keys = original.derived / "stance_keys" / relative
            target_keys = destination.derived / "stance_keys" / relative
            target_sheets = destination.derived / "stance_sheets" / relative
            manifest = read_json(source_keys / "sample.json")
            names = assignments(stage, roster)
            check_assignment(manifest, names)
            target_keys.mkdir(parents=True)
            target_sheets.mkdir(parents=True)
            shutil.copyfile(source_keys / "sample.json", target_keys / "sample.json")
            for role, person in names.items():
                stem = f"{LEGACY[role]}.csv"
                template = issued_sheet(original, person, stage, topic,
                                        original.derived / "stance_sheets" / relative, stem)
                if template is None:
                    raise RehearsalError(f"Restore the issued template in derived/stance_sheets/{relative.as_posix()}.")
                name = sheet_name(person, stage, topic) if "coder_names" in manifest else stem
                shutil.copyfile(template, target_sheets / name)
                key = key_path(source_keys, role)
                shutil.copyfile(key, target_keys / key.name)
    for folder in ("outbox", "manifests"):
        if (original.derived / folder).is_dir():
            shutil.copytree(original.derived / folder, destination.derived / folder,
                            ignore=shutil.ignore_patterns("_superseded", "_raw", ".lock"))


def _safe_message(error, hint):
    if isinstance(error, RehearsalError):
        return str(error)
    # Underlying errors can embed evidence, IDs, rejected cell values, or counts.
    for message in (
        "Freeze the analysis plan and G2 decision rules before issuing a verdict",
        "More development users labelled on both sides are required for grouped calibration",
        "Missing or conflicting text for a reserved evidence ID",
        "The reliability subset does not belong to this development sample",
        "The coding roster differs from the saved assignment.",
        "Missing pass-2 manifest",
        "The authored text must come from the full pass-1 run linked by pass 2",
        "Frozen thresholds do not match this development run and coding protocol",
        "Held-out minority allocation requires an eligible common cohort",
        "Stance predictions do not match the approved thresholds and Pass 2 inputs",
    ):
        if message in str(error):
            return message
    return hint


def _status(step, start, outputs=(), *, code=0, note=None):
    detail = f" | {note}" if note else ""
    print(f"{step} | exit {code} | {perf_counter() - start:.2f}s | outputs {', '.join(outputs) or '-'}{detail}",
          flush=True)


def _failure(step, start, error, hint, *, roots=()):
    code = int(error.code or 1) if isinstance(error, SystemExit) else 1
    cause = (error.__context__ or error) if isinstance(error, SystemExit) else error
    if relative := _relative_error_path(cause, roots):
        hint = f"Cannot access {relative}. {hint}"
    _status(step, start, code=code, note=f"{type(cause).__name__} {_safe_message(cause, hint)}")


def rehearse(source, workspace, mode, *, keep):
    """Build the two-root sandbox, run it, and audit the original data and checkout."""
    start = perf_counter()
    root = project = original = None
    before = None
    result = 1
    try:
        source = source.resolve(strict=True)
        archive = DataPaths(source)
        original = coding_paths(archive)
        root = _workspace_path(workspace, source, original.root)
        before = _original_hashes(archive, original)

        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        copy = root / "repo"
        copy.mkdir()
        project = copy  # Only remove a workspace claimed by this invocation.
        for name, digest in before["repository"].items():
            if digest is not None:
                target = project / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(PROJECT_ROOT / name, target)
        _copy_inputs(original, DataPaths(root))
        scratch = root / "scratch"
        scratch.mkdir()
        env = {name: value for name, value in _git_environment().items() if not name.upper().startswith("WTAD_")}
        env.update(WTAD_DATA_ROOT=str(source), WTAD_CODING_ROOT=str(root),
                   TMP=str(scratch), TEMP=str(scratch), TMPDIR=str(scratch))
        _status("setup", start, ("repo/", "derived/", "scratch/"), note="archive inputs are read in place")
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", CHILD, mode],
                                cwd=project, env=env, stderr=subprocess.DEVNULL).returncode
    except Exception as error:
        _failure("setup", start, error, "Check the private roots, issued manifests and templates, and checkout access.",
                 roots=(root, PROJECT_ROOT, original.root if original else None, source))
    finally:
        if before is not None:
            start = perf_counter()
            try:
                after = _original_hashes(archive, original)
                unchanged = before == after
                _status("isolation", start, code=int(not unchanged), note=" | ".join(
                    f"{name} SHA-256 {'unchanged' if snapshot == after[name] else 'changed'}"
                    for name, snapshot in before.items()))
                if not unchanged:
                    result = 1
            except Exception as error:
                _failure("isolation", start, error, "Could not verify the original input and checkout hashes.")
                result = 1
        if project is not None:
            start = perf_counter()
            try:
                if not keep:
                    if root.resolve(strict=True) != root or _linked(root):
                        raise RehearsalError("The workspace path changed during the rehearsal.")
                    shutil.rmtree(root)
                _status("cleanup", start, note="workspace kept" if keep else "workspace removed")
            except Exception as error:
                _failure("cleanup", start, error, "Could not remove the private workspace.")
                result = 1
    print("Summary | Fix the step reporting an error above before Tuesday." if result
          else "Summary | No steps need fixing before Tuesday for the exercised branch.", flush=True)
    return int(bool(result))


def _neutral_features(text):
    """Extract a sorted multiset of per-post length and closed-class word counts."""
    from .stance_model import POST_SEPARATOR

    features = []
    for post in text.split(POST_SEPARATOR):
        post = EXCLUDED_TOKENS.sub(" ", post)
        words = post.lower().split()
        words = [word.strip(".,;:!?()[]{}'\"") for word in words]
        features.append((sum(char.isalpha() for char in post), words.count("the"), words.count("and")))
    return repr(sorted(features)).encode("ascii")


def _neutral_bucket(features, salt):
    digest = sha256(b"T28 neutral v1 " + bytes([salt]) + features).digest()
    return int.from_bytes(digest[:4], "big") % len(SYNTHETIC_LABELS)


def _templates(paths, roster):
    from .coding_roster import read_issued_sheet
    from .stance_sheets import SHEET_FIELDS, directories, sample_keys

    for topic in G2_TOPICS:
        for stage in STAGES:
            sheets, _ = directories(paths, stage, topic)
            names = assignments(stage, roster)
            for role in CODERS:
                if role not in names:
                    continue
                person = names[role]
                name = sheet_name(person, stage, topic)
                template = issued_sheet(paths, person, stage, topic, sheets, f"{LEGACY[role]}.csv")
                rows = read_issued_sheet(template, SHEET_FIELDS, ("label",))
                keys = {row["display_id"]: (row["user"], tuple(json.loads(row["evidence_ids"])))
                        for row in sample_keys(paths, stage, topic, role)}
                if keys.keys() != {row["display_id"] for row in rows}:
                    raise RehearsalError(f"The issued {stage} {topic} template and key differ.")
                yield topic, stage, role, person, name, rows, keys


def _balanced_salt(templates):
    from collections import Counter

    from .agreement import MINIMUM_CATEGORY_COUNT

    reliability = [[_neutral_features(row["text"]) for row in rows]
                   for _, stage, role, _, _, rows, _ in templates
                   if stage == "dev_reliability" and role == CODERS[0]]
    for salt in range(256):
        counts = [Counter(_neutral_bucket(features, salt) for features in sheet) for sheet in reliability]
        if all(table[bucket] >= MINIMUM_CATEGORY_COUNT + 2
               for table in counts for bucket in range(len(SYNTHETIC_LABELS))):
            return salt
    raise RehearsalError("The neutral evidence features could not populate all development reliability categories.")


def _returns(paths, mode, roster):
    from .stance_sheets import SHEET_FIELDS

    templates = list(_templates(paths, roster))
    salt = _balanced_salt(templates) if mode == "pass" else 0
    filenames = []
    paired = {}
    for topic, stage, role, person, name, rows, keys in templates:
        if role == CODERS[0]:
            paired.clear()
            if mode == "fail":
                random_labels = [SYNTHETIC_LABELS[i % len(SYNTHETIC_LABELS)] for i in range(len(rows))]
                Random(f"T28 labels {topic} {stage}").shuffle(random_labels)
        agreement = Random(f"T28 agreement {topic} {stage}")
        for index, row in enumerate(rows):
            pair = keys[row["display_id"]]
            if role == CODERS[0]:
                label = (SYNTHETIC_LABELS[_neutral_bucket(_neutral_features(row["text"]), salt)] if mode == "pass"
                         else random_labels[index])
                paired[pair] = label
            else:
                label = paired[pair]
                if agreement.random() >= AGREEMENT_PROBABILITY:
                    label = agreement.choice([other for other in SYNTHETIC_LABELS if other != label])
            row["label"] = label
        folder = paths.derived / "inbox" / person.lower()
        folder.mkdir(exist_ok=True)
        messy = (len(filenames) + 1) % 3 == 0
        output = folder / (f"excel_return_{stage}_{topic}.csv" if messy else name)
        with output.open("w", encoding="cp1252" if messy else "utf-8-sig",
                         errors="replace" if messy else "strict", newline="") as stream:
            writer = csv.writer(stream, delimiter=";" if messy else ",")
            writer.writerow(("DISPLAY ID", "TEXT", "LABEL", "Import note – rehearsal") if messy else SHEET_FIELDS)
            for row in rows:
                values = [row[field] for field in SHEET_FIELDS]
                writer.writerow([*values[:2], f" '{values[2].lower()}' ", ""] if messy else values)
        filenames.append(output.relative_to(paths.root).as_posix())
    return salt, filenames


def _freeze(paths, mode, salt):
    from .stance_workflow import _approved_thresholds

    thresholds = PROJECT_ROOT / "config/stance_thresholds.toml"
    proposals = [(paths.derived / "stance_keys/model" / topic / "threshold_proposal.toml").read_text(encoding="utf-8")
                 for topic in G2_TOPICS]
    thresholds.write_text(f"# REHEARSAL {mode} with neutral feature salt {salt}\n" + "\n".join(
        proposal.replace('status = "proposed"', 'status = "frozen" # REHEARSAL', 1) for proposal in proposals),
        encoding="utf-8")
    project = PROJECT_ROOT / "config/project.toml"
    text, replaced = re.subn(r'(?m)^(\[thresholds\]\n[ \t]*status[ \t]*=[ \t]*)"(?:provisional|frozen)".*$',
                             r'\1"frozen" # REHEARSAL', project.read_text(encoding="utf-8"))
    if replaced != 1:
        raise RehearsalError("Could not mark the copied G2 rules frozen.")
    project.write_text(text, encoding="utf-8")
    plan = PROJECT_ROOT / "analysis_plan.md"
    lines = [line for line in plan.read_text(encoding="utf-8-sig").splitlines()
             if not has_frozen_marker(line) and not re.match(r"^G2 (PRIMARY|REPLICATION|FOLLOW_ONLY) ", line.strip())]
    plan.write_text("\n".join(lines) + f"\n\n<!-- REHEARSAL -->\nFROZEN {FREEZE_DATE}\n", encoding="utf-8")
    require_g2_freeze(plan, load_project()["thresholds"]["status"])
    for topic in G2_TOPICS:
        _approved_thresholds(topic, thresholds)


class Chain:
    def __init__(self, paths, mode):
        self.paths = paths
        self.mode = mode
        self.failed = False

    def step(self, step, action, outputs=(), *, note=None):
        start = perf_counter()
        try:
            value = action()
        except (Exception, SystemExit) as error:
            _failure(step, start, error, "See the step name and check its required private inputs or receipts.")
            self.failed = True
            raise
        _status(step, start, outputs(value) if callable(outputs) else outputs,
                note=note(value) if note else None)
        return value

    def cli(self, step, args, outputs, *, capture=False, after=None, note=None):
        from .cli import main

        def run():
            with open(os.devnull, "w", encoding="utf-8") as sink:
                stream = StringIO() if capture else sink
                with redirect_stdout(stream):
                    if main(args):
                        raise RehearsalError("The command rejected a return. Inspect its private intake diagnostics.")
            return after(stream.getvalue() if capture else None) if after else None

        return self.step(step, run, outputs, note=note)

    def run(self, roster, salt):
        from .pass1_state import read_json
        from .stance_eval import development_reliability, gate_input
        from .stance_workflow import _model_directory, read_gate

        for stage in STAGES:
            for person in dict.fromkeys(assignments(stage, roster).values()):
                folder = f"derived/inbox/{person.lower()}"
                files = [f"{folder}/{sheet_name(person, stage, topic).removesuffix('.csv')}.completed.csv"
                         for topic in G2_TOPICS]
                self.cli(f"intake {stage} {person}", ["intake", "--person", person, "--stage", stage],
                         (*files, f"{folder}/_raw/"))
        for stage in ("pilot", "dev"):
            for topic in G2_TOPICS:
                directory = f"derived/stance_keys/{stage if stage == 'pilot' else 'dev_reliability'}/{topic}"
                self.cli(f"stance-eval {stage} {topic}", ["stance-eval", "--stage", stage, "--topic", topic],
                         tuple(f"{directory}/{name}" for name in (
                             "pre_adjudication.csv", "adjudication.csv", "disagreements.csv",
                             "evaluation.json", "evaluation_receipt.json")))
        for topic in G2_TOPICS:
            directory = f"derived/stance_keys/model/{topic}"
            self.cli(f"stance-fit {topic}", ["stance-fit", "--topic", topic],
                     (f"{directory}/threshold_proposal.toml", f"{directory}/development.json"))
        self.step("plan freeze guard", lambda: _freeze(self.paths, self.mode, salt),
                  ("repo/analysis_plan.md", "repo/config/project.toml", "repo/config/stance_thresholds.toml"))
        for topic in G2_TOPICS:
            directory = f"derived/stance_keys/model/{topic}"
            self.cli(f"stance-predict {topic}", ["stance-predict", "--topic", topic],
                     (f"{directory}/stance_{topic}_tfidf_logreg.parquet", f"{directory}/predictions.json"))
        for topic in G2_TOPICS:
            self.cli(f"g2-feasibility {topic}", ["g2-feasibility", "--topic", topic],
                     (f"derived/stance_keys/model/{topic}/g2_feasibility.json",))
        for topic in G2_TOPICS:
            directory = f"derived/stance_keys/dev_reliability/{topic}"
            receipt = _model_directory(self.paths, topic) / "g2_feasibility.json"
            evaluation = self.paths.root / directory / "evaluation.json"
            reliability = development_reliability(gate_input(read_json(evaluation), None), load_project()["thresholds"])
            args = ["gate-g2", "--topic", topic]
            if reliability["pass"]:
                args += ["--feasibility", str(receipt)]
            self.cli(f"gate-g2 {topic}", args,
                     (f"{directory}/gate_g2.json", f"{directory}/gate_g2_receipt.json", f"repo/results/g2_{topic}.json"),
                     after=lambda _: read_gate(self.paths, topic), note=_gate_note)
        selected = self.cli("g2-decision", ["g2-decision", "--date", DECISION_DATE, "--publish"],
                            ("repo/analysis_plan.md", *(f"repo/results/g2_{topic}.json" for topic in G2_TOPICS)),
                            capture=True, after=self.record_decision, note=lambda lines: " / ".join(lines))
        for line in selected:
            role, topic = DECISION.fullmatch(line).groups()
            if role != "FOLLOW_ONLY":
                names = assignments("heldout", roster)
                sheets = [f"derived/stance_sheets/heldout/{topic}/{sheet_name(person, 'heldout', topic)}"
                          for person in names.values()]
                keys = f"derived/stance_keys/heldout/{topic}"
                self.cli(f"stance-sheets heldout {topic}", ["stance-sheets", "--stage", "heldout", "--topic", topic],
                         (*sheets, f"{keys}/sample.json", *(f"{keys}/{role}_key.csv" for role in names)),
                         after=lambda _: self.check_heldout(topic))
        if self.mode == "pass":
            self.cli("coding-outboxes", ["coding-outboxes", "--require-initial"], ("derived/outbox/",))

    def record_decision(self, output):
        lines = output.splitlines()
        if not lines or any(DECISION.fullmatch(line) is None for line in lines):
            raise RehearsalError("The command emitted no valid blinded branch.")
        plan = PROJECT_ROOT / "analysis_plan.md"
        with plan.open("a", encoding="utf-8") as stream:
            stream.write("\n<!-- REHEARSAL G2 decision -->\n" + "\n".join(lines) + "\n")
        follow_only = lines[0].startswith("G2 FOLLOW_ONLY ")
        if follow_only != (self.mode == "fail"):
            branch = " / ".join(lines)
            raise RehearsalError(f"Unexpected branch for {self.mode} mode. {branch}")
        return lines

    def check_heldout(self, topic):
        from .pass1_state import read_json

        sample = read_json(self.paths.derived / "stance_keys/heldout" / topic / "sample.json")
        subset = sample.get("coder_b_subset", {})
        if (subset.get("share") != 0.5 or not subset.get("predicted_minority_sides")
                or sum(row["drawn"] for row in subset["strata"].values()) != (sample["rows"] + 1) // 2):
            raise RehearsalError("Held-out sheets need Claudio's minority-priority half.")


def _gate_note(receipt):
    if receipt["qualifies"]:
        return "QUALIFIED" if receipt["criteria"]["matched_target_posts"]["pass"] else "QUALIFIED | eligible subset"
    names = ("development_reliability", "development_minority_precision", "predicted_minority_accounts",
             "attainable_precision")
    failures = [name for name in names if name in receipt["criteria"] and not receipt["criteria"][name]["pass"]]
    return "DID NOT QUALIFY | " + ", ".join(failures)


def run_disposable(mode):
    """Private child entry point. Scope the feature projection to this interpreter."""
    from unittest.mock import patch

    from . import stance_model
    from .config import load_paths

    paths = coding_paths(load_paths())
    if PROJECT_ROOT != paths.root / "repo" or Path.cwd() != PROJECT_ROOT:
        return 1
    chain = Chain(paths, mode)
    fit, score = stance_model._fit_calibrated, stance_model.probability_a

    def projected(text):
        return [NEUTRAL_TEXTS[_neutral_bucket(_neutral_features(row), salt)] for row in text]

    def fit_neutral(text, *args):
        return fit(projected(text), *args)

    def score_neutral(model, text):
        return score(model, projected(text))

    start = perf_counter()
    try:
        roster = load_roster()
        salt, _ = chain.step("synthetic returns", lambda: _returns(paths, mode, roster), lambda result: result[1],
                             note=lambda _: f"SYNTHETIC {mode} labels")
        with patch.object(stance_model, "_fit_calibrated", fit_neutral), patch.object(
                stance_model, "probability_a", score_neutral):
            chain.run(roster, salt)
    except (Exception, SystemExit) as error:
        if not chain.failed:
            _failure("rehearsal", start, error, "Check the copied configuration and private receipts.")
        return 1
    return 0
