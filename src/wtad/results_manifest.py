"""Inventory public result files and preserve their recorded provenance."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from .analysis_freeze import follow_only_topic
from .config import PROJECT_ROOT, load_paths
from .pass1_state import file_sha256, git_state, read_json, run_lock, utc_now, write_json
from .pass2_text import TOPICS

MANIFEST = Path("results/MANIFEST.json")
PASS2_RESULTS = (
    "attrition_v0_israel_palestine", "attrition_v0_russia_ukraine", "deciding_number_v0", "pass2_diagnostics_v0",
)
LEGACY_COMMANDS = {
    "release_gap": "python -m wtad.release_gap --data-root DATA_ROOT",
    "plain_overlap": "python scripts/rq1_plain_overlap.py --topic all --output results/plain_overlap.json",
    "live_2026_gap_fill": "python scripts/live_gap_record.py",
    **{f"live_2026_{topic}": f"python -m wtad live-analysis --topic {topic}" for topic in TOPICS},
    **{f"live_2026_exploratory_{topic}": f"python -m wtad live-exploratory --topic {topic}" for topic in TOPICS},
    "s2_twitter2010": "python -m wtad supporting --s2",
    "rq1_synthetic": "python -m wtad rq1 --synthetic",
    "inference_coverage_synthetic": "python -m wtad rq1 --synthetic",
    "rq2_synthetic": "python -m wtad rq2 --synthetic",
    "rq3_synthetic": "python -m wtad rq3 --synthetic",
    "null_diagnostics_synthetic": "python -m wtad null-diagnostics --synthetic",
}
FIGURE_SOURCES = {
    "release_gap_monthly": "release_gap",
    "rq3_concentration_synthetic": "rq3_synthetic",
    "rq3_removal_synthetic": "rq3_synthetic",
    "rq3_concentration": "rq3",
    "rq3_removal": "rq3",
    "s1_weekly": "s1",
    "s2_benchmark": "s2_twitter2010",
    **{f"network_degree_{topic}": f"network_description_{topic}" for topic in TOPICS},
}
FOLLOW_FIGURES = {
    "rq1": ("only", "null", "exploratory"), "null": ("null",), "rq2": ("only", "exploratory"),
    "rq1_checks": ("only",), "rq1_null_contrasts": ("null_exploratory",),
}
FOLLOW_FIGURE_INPUTS = {f"follow_{figure}_{topic}": [f"follow_{result}_{topic}" for result in results]
                        for figure, results in FOLLOW_FIGURES.items() for topic in TOPICS}


def _config_digest(hashes):
    encoded = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    return sha256(encoded).hexdigest()


def _git_state(project):
    try:
        return git_state(project)
    except (OSError, subprocess.CalledProcessError):
        return {"head": None, "branch": None, "dirty": None, "diff_sha256": None}


def generation_record(project, command, *, config_names=("project.toml",), synthetic=False, **inputs):
    configs = {f"config/{name}": file_sha256(project / "config" / name) for name in config_names}
    return {"generating_command": command, "config_sha256": _config_digest(configs), "config_files": configs,
            "pass1_reuse_key": inputs.pop("pass1_reuse_key", None),
            "pass2_manifest_sha256": inputs.pop("pass2_manifest_sha256", None),
            "git": None if synthetic else _git_state(project),
            "utc_time": None if synthetic else utc_now(), **inputs}


def artifacts(project):
    paths = set((project / "results").glob("*.json")) | set((project / "figures").glob("*"))
    return {path.relative_to(project).as_posix(): path for path in sorted(paths)
            if path.is_file() and path != project / MANIFEST}


def _legacy_pass_inputs(payload, derived):
    key = payload.get("pass1_reuse_key")
    source = payload.get("source_directory") or ""
    if not re.fullmatch(r"pass1(?:_trial_\w+)?", source) or derived is None:
        return key, None, {}
    if key:
        path = derived / source.replace("pass1", "pass2", 1) / "pass2_manifest.json"
        if path.is_file():
            contents = path.read_bytes()
            manifest = json.loads(contents)
            fields = ("pass1_reuse_key", "scope", "source_directory", "input_members", "primary_k", "provenance")
            if all(manifest.get(field) == payload.get(field) for field in fields):
                return key, sha256(contents).hexdigest(), {}
    else:
        path = derived / source / "pass1_manifest.json"
        if path.is_file():
            manifest = read_json(path)
            if (manifest.get("scope") == payload.get("scope")
                    and manifest.get("limit_members") == payload.get("limit_members")
                    and manifest.get("row_counts", {}).get("posts") == payload.get("posts", {}).get("rows")):
                return manifest.get("reuse_key"), None, manifest.get("reuse_components", {}).get("config", {})
    return key, None, {}


def _legacy_record(path, source, payload, derived, snapshot):
    provenance = payload.get("provenance", {})
    key, pass2, prefix_config = _legacy_pass_inputs(payload, derived)
    hashes = provenance.get("file_sha256", provenance.get("sha256", {}))
    configs = {name: digest for name, digest in hashes.items() if name.startswith("config/")} or prefix_config
    command = LEGACY_COMMANDS.get(source)
    pass1_names = ("pass1_summary", "pass1_summary_prefix")
    if source in (*PASS2_RESULTS, *pass1_names):
        target = "pass1-reconcile" if source in pass1_names else "pass2"
        command = f"python -m wtad {target}"
        if match := re.fullmatch(r"pass1_trial_(\d+)([a-z]*)", payload.get("source_directory") or ""):
            command += f" --limit-members {match[1]}"
            if match[2]:
                command += f" --trial-suffix {match[2]}"
    if path.name == "release_gap_monthly.png":
        command = "python scripts/plot_release_gap.py results/release_gap.json figures/release_gap_monthly.png"
    elif path.stem == "s2_benchmark":
        command = "python -m wtad figures"
    is_figure = path.parent.name == "figures"
    return {
        "generating_command": command,
        "config_sha256": _config_digest(configs) if configs else snapshot["config_sha256"],
        "config_files": configs or snapshot["config_files"],
        "pass1_reuse_key": key,
        "pass2_manifest_sha256": pass2,
        "git": provenance.get("git", snapshot["git"]),
        "utc_time": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
        "provenance_sources": {
            "generating_command": "task report" if command else "unavailable",
            "config": ("figure input" if is_figure else "archived") if configs else "inventory snapshot",
            "git": ("figure input" if is_figure else "archived") if "git" in provenance else "inventory snapshot",
            "utc_time": "file modification time",
            "pass1_reuse_key": "recorded or matched" if key else (
                "unavailable" if source in ("release_gap", *pass1_names, *PASS2_RESULTS) else "not applicable"),
            "pass2_manifest_sha256": f"matched {payload['scope']} manifest" if pass2 else (
                "unavailable" if source in PASS2_RESULTS else "not applicable"),
        },
    }


def write_manifest(project=PROJECT_ROOT):
    with run_lock((project / MANIFEST).parent):
        entries = _write_manifest(project)
    print(f"{MANIFEST.as_posix()}: {len(entries)} artifacts")
    return entries


def publish_result(project, filename, payload):
    """Write a producer result and update its entry in the public inventory."""
    destination = project / MANIFEST
    path = destination.with_name(filename)
    with run_lock(destination.parent):
        write_json(path, payload)
        if not destination.exists():
            _write_manifest(project)
            return
        manifest = read_json(destination)
        manifest["artifacts"][path.relative_to(project).as_posix()] = payload["generation"] | {
            "provenance_sources": "producer", "sha256": file_sha256(path),
        }
        write_json(destination, manifest)


def _write_manifest(project):
    files = artifacts(project)
    try:
        derived = load_paths(project).derived
    except ValueError:
        derived = None
    configs = {path.relative_to(project).as_posix(): file_sha256(path)
               for path in sorted((project / "config").glob("*.toml")) if path.name != "paths.local.toml"}
    snapshot = {"config_sha256": _config_digest(configs), "config_files": configs,
                "git": _git_state(project), "utc_time": utc_now()}
    json_files = {path.stem: path.read_bytes() for name, path in files.items() if name.startswith("results/")}
    payloads = {name: json.loads(contents) for name, contents in json_files.items()}
    entries = {}
    for name, path in files.items():
        is_result = name.startswith("results/")
        source = path.stem if is_result else FIGURE_SOURCES.get(path.stem, path.stem)
        if not is_result and source == "rq2" and "rq1" in payloads:
            reaction = f"rq2_evaluation_{payloads['rq1'].get('topic')}"
            if reaction in payloads:
                source = reaction
        if not is_result and (match := re.fullmatch(r"(null_diagnostics|rq3_removal)_(israel_palestine|russia_ukraine)",
                                                   source)):
            figure, topic = match.groups()
            source = f"{'rq1' if figure == 'null_diagnostics' else 'rq3'}_{topic}"
            fallback = f"follow_only_{topic}"
            plan = project / "analysis_plan.md"
            if figure == "rq3_removal" and fallback in payloads and plan.is_file():
                if follow_only_topic(plan.read_text(encoding="utf-8-sig")) == topic:
                    source = fallback
        follow_inputs = [] if is_result else FOLLOW_FIGURE_INPUTS.get(path.stem.removesuffix("_slide"), [])
        if follow_inputs:
            source = follow_inputs[0]
        payload = payloads.get(source)
        if not isinstance(payload, dict):
            payload = {}
        if isinstance(payload.get("generation"), dict):
            provenance = payload["generation"] | {"provenance_sources": "producer" if is_result else "figure input"}
            if is_result and not provenance.get("generating_command") and source in LEGACY_COMMANDS:
                provenance["generating_command"] = LEGACY_COMMANDS[source]
            if not is_result and not source.startswith("network_description_"):
                provenance["generating_command"] = f"python -m wtad {'follow-figures' if follow_inputs else 'figures'}"
        else:
            provenance = _legacy_record(path, source, payload, derived, snapshot)
        if not is_result and source in json_files:
            inputs = [item for item in follow_inputs if item in json_files] or [source]
            if source.startswith("rq1_"):
                decomposition = source.replace("rq1_", "rq2_decomposition_", 1)
                if path.stem == source and decomposition in json_files:
                    inputs.append(decomposition)
            provenance["figure_inputs"] = {f"results/{item}.json": sha256(json_files[item]).hexdigest()
                                           for item in inputs}
        digest = sha256(json_files[source]).hexdigest() if is_result else file_sha256(path)
        entries[name] = provenance | {"sha256": digest}
    destination = project / MANIFEST
    write_json(destination, {"schema_version": 1, "inventory": snapshot, "artifacts": entries})
    return entries
