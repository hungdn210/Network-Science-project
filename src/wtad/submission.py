"""Inventory the code, private input bundle and fixture without writing files."""

import csv
from hashlib import file_digest
import json
from pathlib import Path
import re

from .analysis_freeze import has_frozen_marker
from .config import PROJECT_ROOT
from .report_checker import check_report
from .submission_private import RELATIVE_FILES, validate_native

MIB = 1024**2
LIMITS = {"code": 100 * MIB, "private": 2048 * MIB, "fixture": 10 * MIB}
ROOT_FILES = (".gitattributes", ".gitignore", ".python-version", "README.md", "CONTRIBUTIONS.md",
              "Makefile", "analysis_plan.md", "pyproject.toml", "uv.lock")
SOURCE_RULES = {".github/workflows": {".yml", ".yaml"}, "checkpoints": {".md"},
                "config": {".toml"}, "docs": {".md"}, "meetings": {".md"},
                "report": {".md", ".tex", ".bib"}, "scripts": {".py"}, "src/wtad": {".py"},
                "tests": {".py"}}
TOPIC_SUFFIX = r"_(?:israel_palestine|russia_ukraine)"
RESULT_STEMS = re.compile(
    r"(?:attrition_v0|dry_run|proximity_feasibility|sensitivity|topicality)_(?:israel_palestine|russia_ukraine)"
    r"|stance_validation_(?:israel_palestine|russia_ukraine)_(?:pilot|dev|heldout|minority_verification)"
    r"|pass1_summary(?:_prefix)?|pass2_diagnostics_v0|deciding_number_v0|release_gap|report_data_provenance|api_timing_audit"
    r"|rq[123](?:_synthetic)?|s1(?:_synthetic)?|s2_twitter2010"
    r"|(?:inference_coverage|null_diagnostics|kappa_validation)_synthetic"
    rf"|(?:rq1|rq2_decomposition|rq2_evaluation|rq3|follow_only|g2|network_description){TOPIC_SUFFIX}"
)
FIGURE_STEMS = re.compile(
    r"rq1(?:_same_post)?(?:_synthetic)?|rq2(?:_synthetic)?|rq3_(?:removal|concentration)(?:_synthetic)?"
    r"|release_gap_monthly|s2_twitter2010|(?:inference_coverage|null_diagnostics)_synthetic"
    rf"|(?:rq1|rq2_decomposition|rq3_removal|follow_only|null_diagnostics|sensitivity|network_degree){TOPIC_SUFFIX}"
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
GROUPS = {"derived-tables", "annotations", "api-samples"}
SAFE_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
DIGEST = re.compile(r"[0-9a-f]{64}")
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


def _public_artifacts(project):
    manifest = _ordinary_file(project / "results/MANIFEST.json", project)
    inventory = json.loads(manifest.read_bytes())
    if not isinstance(inventory, dict) or inventory.get("schema_version") != 1 or not isinstance(inventory.get("artifacts"), dict):
        raise ValueError("Expected the version 1 public result manifest.")
    entries = inventory["artifacts"]
    yield manifest
    for name in sorted(entries):
        path = Path(name)
        if (len(path.parts) != 2 or path.as_posix() != name or not (
                name == "figures/.gitkeep"
                or (path.parent == Path("results") and path.suffix == ".json" and RESULT_STEMS.fullmatch(path.stem))
                or (path.parent == Path("figures") and path.suffix in {".png", ".pdf"}
                    and FIGURE_STEMS.fullmatch(path.stem)))):
            raise ValueError("Result manifest lists an unapproved public artifact.")
        source = _ordinary_file(project / path, project)
        with source.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != entries[name]["sha256"]:
                raise ValueError(f"Public artifact checksum differs from the manifest: {name}")
        yield source


def _code_files(project, report):
    yield from (project / name for name in ROOT_FILES)
    yield from _public_artifacts(project)
    for directory, suffixes in SOURCE_RULES.items():
        for path in (project / directory).rglob("*"):
            relative = path.relative_to(project)
            if (path.suffix in suffixes and not path.is_dir() and "__pycache__" not in relative.parts
                    and not relative.is_relative_to("tests/fixture") and relative != Path("config/paths.local.toml")):
                yield path
    if report.is_file():
        yield report


def _result_fields(value):
    if isinstance(value, dict):
        return (bool(RAW_RESULT_FIELDS.intersection(value)) or any(
            isinstance(value.get(field), str) and value[field] for field in ("text", "notes"))
            or any(map(_result_fields, value.values())))
    if isinstance(value, list):
        return any(map(_result_fields, value))
    return False


def _public_privacy(path, root):
    relative = path.relative_to(root).as_posix()
    if path.suffix in {".pdf", ".png"}:
        # Only figure names emitted by known aggregate plotters are admitted.
        return
    contents = path.read_text(encoding="utf-8-sig")
    if RAW_MARKER.search(contents) or (path.suffix == ".json" and _result_fields(json.loads(contents))):
        raise ValueError(f"Possible post text or identifier in public archive member: {relative}")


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


def _private_files(root):
    manifest = _ordinary_file(root / "manifest.json", root)
    inventory = json.loads(manifest.read_bytes())
    if not isinstance(inventory, dict) or set(inventory) != {"schema_version", "files"} or inventory["schema_version"] != 1:
        raise ValueError("Expected the version 1 private bundle manifest.")
    items = inventory["files"]
    if not isinstance(items, dict):
        raise ValueError("Expected a files object in the private bundle manifest.")
    groups = set()
    yield manifest
    for name, entry in sorted(items.items()):
        path = Path(name)
        api = (len(path.parts) == 2 and path.parts[0] == "api-samples" and path.suffix == ".csv"
               and SAFE_NAME.fullmatch(path.stem))
        if path.as_posix() != name or not (api or RELATIVE_FILES.fullmatch(name)):
            raise ValueError("Unapproved entry in the private bundle manifest.")
        if (not isinstance(entry, dict) or set(entry) != {"bytes", "sha256"}
                or type(entry["bytes"]) is not int or not 0 < entry["bytes"] <= LIMITS["private"]
                or not isinstance(entry["sha256"], str) or not DIGEST.fullmatch(entry["sha256"])):
            raise ValueError(f"Invalid size or SHA-256 in the private bundle manifest: {name}")
        source = _ordinary_file(root / path, root)
        with source.open("rb") as stream:
            if source.stat().st_size != entry["bytes"] or file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError(f"Private file differs from the manifest: {name}")
        if api:
            for _ in api_rows(source, name):
                pass
        else:
            validate_native(source, name, raw_marker=RAW_MARKER, raw_fields=_result_fields)
        groups.add(path.parts[0])
        yield source
    if groups != GROUPS:
        raise ValueError(f"Missing private bundle groups: {', '.join(sorted(GROUPS - groups))}")
    if {p.relative_to(root).as_posix() for p in root.rglob("*") if not p.is_dir()} != items.keys() | {"manifest.json"}:
        raise ValueError("Private bundle contains files outside its manifest.")


def _members(kind, root, paths):
    files = sorted({_ordinary_file(path, root) for path in paths})
    sizes = {path.relative_to(root).as_posix(): path.stat().st_size for path in files}
    total = sum(sizes.values())
    limit = LIMITS[kind]
    if total > limit:
        raise ValueError(f"{kind} total {total} bytes exceeds the {limit}-byte limit.")
    return sizes, total, limit


def package_listing(staging, report, *, allow_draft=False, project=PROJECT_ROOT):
    project = project.resolve()
    if not allow_draft and not has_frozen_marker((project / "analysis_plan.md").read_text(encoding="utf-8-sig")):
        raise ValueError("analysis_plan.md is not frozen.")
    report = project / report
    if not report.is_relative_to(project / "report") or not report.resolve().is_relative_to(project / "report"):
        raise ValueError("--report-source must be within report/.")
    if not allow_draft:
        if not report.is_file():
            raise ValueError("check-report failed: final report source is missing.")
        checked, issues = check_report(report, project=project)
        if issues:
            # Only counts are printed because the input could contain an unapproved value.
            raise ValueError(f"check-report failed ({checked} markers, {len(issues)} issues).")
        print(f"check-report: {checked} markers, 0 issues")
    staging = (staging or project / "data/submission-staging").resolve()
    private = staging / "private"
    if private.resolve() != private or not (private / "manifest.json").is_file():
        raise ValueError("Missing prepared private/manifest.json in the staging directory. See docs/REBUILD.md.")
    code = list(_code_files(project, report))
    fixture = sorted((project / "tests/fixture").glob("*.py"))
    if set(fixture) != {project / "tests/fixture" / name for name in ("__init__.py", "generate.py")}:
        raise ValueError("Missing synthetic fixture source.")
    for path in code:
        _public_privacy(_ordinary_file(path, project), project)
    listings = [("code", _members("code", project, code)), ("private", _members("private", private, _private_files(private))),
                ("fixture", _members("fixture", project, fixture))]
    for kind, (sizes, total, limit) in listings:
        print(f"[{kind}] {len(sizes)} files, {total} bytes / {limit} bytes")
        for name, size in sizes.items():
            prefix = "private/" if kind == "private" else ""
            print(f"{size:>10}  {prefix}{name}")
    print("package dry-run: listing validated")
    return 0
