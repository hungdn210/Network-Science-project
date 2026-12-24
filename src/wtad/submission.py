"""Validate and write the public submission archive."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT_FILES = (".gitattributes", ".gitignore", ".python-version", "README.md", "START_HERE.md",
              "Makefile", "analysis_plan.md", "pyproject.toml", "uv.lock")
SOURCE_RULES = {".github/workflows": {".yml", ".yaml"}, "config": {".toml"}, "docs": {".md"},
                "report/final": {".md", ".tex", ".bib"}, "scripts": {".py"}, "src": {".py"},
                "tests": {".py"}}
EXCLUDED_PATHS = tuple(map(Path, ("config/paths.local.toml", "docs/task_reports",
                                 "docs/RUNBOOK_RETURNS.md", "docs/TEAM_GUIDE_NICOLA_CLAUDIO.md",
                                 "checkpoints", "meetings", "report/draft", "report/slides")))
EXCLUDED_DIRS = {".git", ".pytest_cache", ".uv-cache", ".pip-cache", ".venv", "__pycache__"}
TOPIC_SUFFIX = r"_(?:israel_palestine|russia_ukraine)"
RESULT_STEMS = re.compile(
    r"(?:attrition_v0|dry_run|proximity_feasibility|sensitivity|topicality)_(?:israel_palestine|russia_ukraine)"
    r"|stance_validation_(?:israel_palestine|russia_ukraine)_(?:pilot|dev|heldout|minority_verification)"
    r"|pass1_summary(?:_prefix)?|pass2_diagnostics_v0|deciding_number_v0|release_gap|report_data_provenance|api_timing_audit"
    r"|rq[123](?:_synthetic)?|s1(?:_synthetic)?|s2_twitter2010"
    r"|(?:inference_coverage|null_diagnostics|kappa_validation)_synthetic"
    rf"|(?:rq1|rq2_decomposition|rq2_evaluation|rq3|follow_only|g2|network_description){TOPIC_SUFFIX}"
    rf"|follow_(?:null|exploratory|null_exploratory(?:_all)?|bridge_matched|communities){TOPIC_SUFFIX}"
    rf"|(?:comparison(?:_null)?|period_split){TOPIC_SUFFIX}"
    rf"|live_2026(?:_exploratory)?{TOPIC_SUFFIX}|live_2026_gap_fill|topic_overlap|plain_overlap"
)
FIGURE_STEMS = re.compile(
    r"rq1(?:_same_post)?(?:_synthetic)?|rq2(?:_synthetic)?|rq3_(?:removal|concentration)(?:_synthetic)?"
    r"|release_gap_monthly|s2_twitter2010|(?:inference_coverage|null_diagnostics)_synthetic"
    rf"|(?:rq1|rq2_decomposition|rq3_removal|follow_only|null_diagnostics|sensitivity|network_degree){TOPIC_SUFFIX}"
    rf"|follow_(?:rq1|rq2|null|rq1_checks|rq1_null_contrasts){TOPIC_SUFFIX}(?:_slide)?"
    r"|s1_weekly|s2_benchmark"
)
RAW_MARKER = re.compile(
    r"\bat://(?:did:|[\w-]+\.)[^\s]+|\bdid:plc:[a-z2-7]{24}\b|\bdid:web:[\w-]+\.[\w.:-]+"
    r"|\b[\w-][\w.-]*\.bsky\.social\b|\bbsky\.app/profile/[\w.-]+"
    r"|[\"'](?:user_id|post_id|source_post_id|target_post_id|actor_id|account_id)[\"']\s*:\s*"
    r"[\"']?\d{5,}\b|[\"'](?:raw_text|post_text|actor_text|target_text)[\"']\s*:\s*[\"'][^\"'\n]+",
    re.IGNORECASE,
)
RAW_RESULT_FIELDS = {"raw_text", "post_text", "actor_text", "target_text", "user_id", "account_id",
                     "post_id", "source_post_id", "target_post_id", "handle", "did", "uri", "evidence_ids"}
PSEUDONYM = re.compile(r"[a-z][a-z0-9_]*_[0-9a-f]{64}")
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z")
API_KEYS = set("account_key record_key subject_key".split())
API_NUMBERS = set("clock_difference_seconds lag_seconds".split())
API_CATEGORIES = {"in_window": re.compile(r"yes|no"), "recovery_status": re.compile(r"recovered|missing"),
                  "request_status": re.compile(r"ok|empty|error"), "layer": re.compile(r"reply|quote|repost")}
API_TIMES = set("retrieved_at_utc created_at_utc subject_created_at_utc record_time_utc subject_time_utc".split())


def _ordinary_file(path, root):
    if not path.is_file() or path.resolve() != root / path.relative_to(root):
        raise ValueError(f"Expected an ordinary file inside the bundle: {path.relative_to(root).as_posix()}")
    return path


def _excluded(relative):
    return bool(EXCLUDED_DIRS.intersection(relative.parts)) or any(
        relative.is_relative_to(path) for path in EXCLUDED_PATHS)


def _public_artifacts(project):
    manifest = _ordinary_file(project / "results/MANIFEST.json", project)
    contents = manifest.read_bytes()
    inventory = json.loads(contents)
    if not isinstance(inventory, dict) or inventory.get("schema_version") != 1 or not isinstance(inventory.get("artifacts"), dict):
        raise ValueError("Expected the version 1 public result manifest.")
    entries = inventory["artifacts"]
    yield "results/MANIFEST.json", contents
    for name, entry in entries.items():
        path = Path(name)
        if (len(path.parts) != 2 or path.as_posix() != name or not (
                name == "figures/.gitkeep"
                or (path.parent == Path("results") and path.suffix == ".json" and RESULT_STEMS.fullmatch(path.stem))
                or (path.parent == Path("figures") and path.suffix in {".png", ".pdf"}
                    and FIGURE_STEMS.fullmatch(path.stem)))):
            raise ValueError("Result manifest lists an unapproved public artifact.")
        contents = _ordinary_file(project / path, project).read_bytes()
        if not isinstance(entry, dict) or sha256(contents).hexdigest() != entry.get("sha256"):
            raise ValueError(f"Public artifact checksum differs from the manifest: {name}")
        yield name, contents


def _code_files(project):
    yield from (project / name for name in (*ROOT_FILES, "report/references.bib", "docs/rebuild_carried_over.txt"))
    for directory, suffixes in SOURCE_RULES.items():
        for path in (project / directory).rglob("*"):
            relative = path.relative_to(project)
            if path.suffix in suffixes and not path.is_dir() and not _excluded(relative):
                yield path


def _result_fields(value):
    if isinstance(value, dict):
        return (bool(RAW_RESULT_FIELDS.intersection(value)) or any(
            isinstance(value.get(field), str) and value[field] for field in ("text", "notes"))
            or any(map(_result_fields, value.values())))
    if isinstance(value, list):
        return any(map(_result_fields, value))
    return False


def check_public_text(name, contents):
    text = contents.decode("utf-8-sig")
    if RAW_MARKER.search(text) or (name.endswith(".json") and _result_fields(json.loads(text))):
        raise ValueError(f"Possible post text or identifier in public archive member: {name}")


def api_rows(path, name):
    validators = dict.fromkeys(API_KEYS, PSEUDONYM) | dict.fromkeys(API_NUMBERS, NUMBER) | API_CATEGORIES
    validators.update(dict.fromkeys(API_TIMES, TIME))
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if (len(header) != len(set(header)) or set(header) - validators.keys()
                or "account_key" not in header):
            raise ValueError(f"API table needs permitted fields and an account pseudonym: {name}")
        account = header.index("account_key")
        for line, row in enumerate(reader, 2):
            if (len(row) != len(header) or not row[account]
                    or any(value and not validators[field].fullmatch(value) for field, value in zip(header, row))):
                raise ValueError(f"Invalid private table value: {name}, row {line}")
            yield dict(zip(header, row, strict=True))
        if reader.line_num < 2:
            raise ValueError(f"Private table is empty: {name}")


def write_package(project, report=None, *, dry_run=False):
    project = project.resolve()
    members = dict(_public_artifacts(project))
    for path in _code_files(project):
        members[path.relative_to(project).as_posix()] = _ordinary_file(path, project).read_bytes()
    if report is not None:
        source = (project / report).resolve()
        if (report.suffix.lower() != ".pdf" or not source.is_file()
                or (source.is_relative_to(project) and _excluded(source.relative_to(project)))):
            raise ValueError("--report must point to a submission PDF.")
        members[f"report/{report.name}"] = source.read_bytes()

    ordered = sorted(members.items())
    for name, contents in ordered:
        if Path(name).suffix.lower() not in {".pdf", ".png"}:
            check_public_text(name, contents)
    if dry_run:
        for name, contents in ordered:
            print(f"{len(contents):>10}  {name}")
        return 0

    output = project / "dist/wtad_submission.zip"
    output.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        staged = Path(temporary) / output.name
        with ZipFile(staged, "w") as archive:
            for name, contents in ordered:
                member = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                member.create_system = 3
                member.external_attr = 0o100644 << 16
                archive.writestr(member, contents, compress_type=ZIP_DEFLATED)
        staged.replace(output)
    print(output.relative_to(project).as_posix())
    return 0
