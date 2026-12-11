"""Validate pass 1 and publish the blinded pass-2 tables and reports."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter
import tomllib

import duckdb

from .coding_roster import load_roster, private_path, return_path, supersede
from .config import PROJECT_ROOT, load_pass1, load_project
from .pass1 import MEMBERS_PER_CHUNK, load_pass1_manifest
from .pass1_state import file_sha256, peak_rss_bytes, run_lock, run_provenance, write_json
from .pass2_sheets import (check_topicality_templates, coding_secret, export_coding, export_traces,
                           repost_diagnostics, trace_sample, write_csv)
from .pass2_tables import LAYERS, cleanup_summary, dictionary_summary, evaluate, export_interfaces, join_summary, joined_actions
from .pass2_tables import post_index, raw_views, text_populations
from .pass2_text import TOPICS, Dictionaries
from .private_paths import coding_paths

INPUT_TABLES = ("posts", "actions", "row_fingerprints", "authored_text", "other_text")
CONFIG_FILES = ("config/pass2.toml", "config/dictionaries_v0.toml", "config/project.toml", "config/coders.toml")
CODE_FILES = ("src/wtad/pass2.py", "src/wtad/pass2_tables.py", "src/wtad/pass2_sheets.py", "src/wtad/pass2_text.py")


@dataclass(frozen=True)
class Settings:
    dictionaries: Dictionaries
    anchor_dictionary: str
    memory_gb: int
    threads: int
    late_days: int
    evidence_percent: int
    thresholds: tuple[int, ...]
    primary_threshold: int
    coding_per_stratum: int
    traces_per_layer: int
    mismatch_examples: int
    label_seed: int
    coding_enrichment_seed: int
    coding_random_seed: int
    trace_seed: int

    @classmethod
    def load(cls, project, window):
        with (project / CONFIG_FILES[0]).open("rb") as stream:
            data = tomllib.load(stream)
        settings = cls(Dictionaries(project / CONFIG_FILES[1], window.superset_terms), data["anchor_dictionary"],
                       data["memory_gb"], data["threads"], data["late_target_days"], data["evidence_percent"],
                       tuple(data["evidence_thresholds"]), data["primary_threshold"], data["coding_per_stratum"],
                       data["traces_per_layer"], data["mismatch_examples_per_class"],
                       load_project(project)["seeds"]["label_split"], data["seeds"]["coding_enrichment"],
                       data["seeds"]["coding_random"], data["seeds"]["hand_trace"])
        if (settings.anchor_dictionary not in ("strict", "broad") or not 1 <= settings.memory_gb <= 6
                or settings.threads < 1 or settings.late_days != 14 or settings.evidence_percent != 30
                or settings.thresholds != (1, 3, 5) or settings.primary_threshold != 3
                or min(settings.coding_per_stratum, settings.traces_per_layer, settings.mismatch_examples) < 1
                or len({settings.coding_enrichment_seed, settings.coding_random_seed, settings.trace_seed}) != 3):
            raise ValueError("Invalid pass-2 settings")
        return settings


def manifest_files(source, manifest, tables=INPUT_TABLES):
    files = {name: [] for name in tables}
    for entry in sorted(manifest["member_ranges"].values(), key=lambda item: item["member_range"][0]):
        for table in tables:
            info = entry["files"][table]
            if Path(info["name"]).name != info["name"]:
                raise ValueError(f"Invalid pass-1 chunk name for {table}")
            path = source / table / info["name"]
            if path.stat().st_size != info["bytes"]:
                raise ValueError(f"Pass-1 Parquet size differs from the manifest for {table}")
            files[table].append(path.as_posix())
    if not manifest["member_ranges"]:
        raise ValueError("No completed pass-1 chunks in the manifest")
    return files


def write_attrition(path, topic, data, scope_text, dictionary, primary):
    headers = "| Stage | Reply | Quote | Repost |\n| --- | ---: | ---: | ---: |"
    lines = [f"# Attrition v0 · {topic.replace('_', ' ').title()}", "", f"**{scope_text}.** {dictionary.title()} target dictionary.",
             "", "Each cell gives events / distinct source accounts / distinct target accounts. The final stage counts ordered account pairs.",
             "", headers]

    def append(stage, counts):
        totals = [" / ".join(f"{counts[layer][metric]:,}" for metric in ("events", "distinct_sources", "distinct_targets"))
                  for layer in LAYERS]
        lines.append(f"| {stage} | " + " | ".join(totals) + " |")

    for i, (stage, counts) in enumerate(data["stages_1_to_6"].items(), 1):
        append(f"{i}. {stage.replace('_', ' ').capitalize()}", counts)
    append("After excluding evidence and its exact text copies", data["after_evidence_exclusion"])
    for k, stages in data["stages_7_to_9_by_k"].items():
        lines.extend(["", f"## k = {k}" + (" (primary)" if int(k) == primary else ""), "", headers])
        for i, (stage, counts) in enumerate(stages.items(), 7):
            append(f"{i}. {stage.replace('_', ' ').capitalize()}", counts)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@contextmanager
def measure_scratch(directory):
    stopped = Event()
    peaks = {"scratch_bytes": 0, "duckdb_spill_bytes": 0}

    def sample():
        while True:
            total = spill = 0
            for path in directory.rglob("*"):
                try:
                    if path.is_file():
                        size = path.stat().st_size
                        total += size
                        if path.parent == directory / "spill":
                            spill += size
                except FileNotFoundError:
                    continue
            peaks["scratch_bytes"] = max(peaks["scratch_bytes"], total)
            peaks["duckdb_spill_bytes"] = max(peaks["duckdb_spill_bytes"], spill)
            if stopped.wait(0.25):
                return

    watcher = Thread(target=sample, daemon=True)
    watcher.start()
    try:
        yield peaks
    finally:
        stopped.set()
        watcher.join()


def build_population(db, files, expected_actions, settings, window, late_start, phase):
    raw_views(db, files, settings, window)
    repeated = phase("post_index", post_index, db)
    phase("target_joins", joined_actions, db)
    actual = db.execute("SELECT count(*) FROM action_states").fetchone()[0]
    if actual != expected_actions:
        raise ValueError("Pass-2 candidate count differs from the pass-1 manifest")
    resolution = join_summary(db)
    cleanup = cleanup_summary(db)
    phase("text_populations", text_populations, db, settings, late_start)
    dictionaries = dictionary_summary(db)
    attrition, deciding, splits = phase("attrition_and_feasibility", evaluate, db, settings)
    return attrition, deciding, {"dictionary_counts": dictionaries, "post_id_cleanup": repeated,
                                "action_cleanup": cleanup, "target_resolution": resolution, "evidence_split": splits}


def report_metadata(project, source, manifest, settings, window, late_date):
    provenance = run_provenance(project) | {"file_sha256": {name: file_sha256(project / name)
                                                            for name in (*CONFIG_FILES, *CODE_FILES)}}
    scope = manifest["scope"]
    return {"version": "v0", "scope": scope, "scope_note": "prefix only" if scope == "prefix" else "full archive",
            "source_directory": source.name, "pass1_reuse_key": manifest["reuse_key"],
            "input_members": manifest["members"], "input_rows": manifest["row_counts"],
            "anchor_dictionary": settings.anchor_dictionary, "primary_k": settings.primary_threshold,
            "deciding_number_primary": "both_endpoints", "deciding_number_secondary": "actors_only",
            "late_target_start": late_date.isoformat(), "archive_window": [window.window_start.isoformat(),
                                                                           window.window_end.isoformat()],
            "label_split_seed": settings.label_seed, "provenance": provenance}


def publish_aggregates(project, metadata, diagnostics, attrition, deciding):
    for directory in (project / "results", project / "docs"):
        directory.mkdir(exist_ok=True)
    for topic, data in attrition.items():
        name = f"attrition_v0_{topic}"
        write_json(project / "results" / f"{name}.json", metadata | {"topic": topic} | data)
        write_attrition(project / "docs" / f"{name}.md", topic, data, metadata["scope_note"].capitalize(),
                        metadata["anchor_dictionary"], metadata["primary_k"])
    write_json(project / "results" / "deciding_number_v0.json", metadata | {"topics": deciding})
    write_json(project / "results" / "pass2_diagnostics_v0.json", metadata | diagnostics)


def run_pass2(paths, limit_members=None, *, trial_suffix="", members_per_chunk=MEMBERS_PER_CHUNK,
              project=PROJECT_ROOT, progress=print):
    started = perf_counter()
    if limit_members is not None and limit_members < 1:
        raise ValueError("Member limit must be positive")
    source, manifest, _ = load_pass1_manifest(paths, limit_members, trial_suffix=trial_suffix,
                                             members_per_chunk=members_per_chunk, project=project, check_raw=False)
    files = manifest_files(source, manifest)
    scope = "prefix" if limit_members is not None else "full"
    if manifest["scope"] != scope:
        raise ValueError("Pass-1 manifest scope differs from the requested run")
    scope_text = "Prefix only" if scope == "prefix" else "Full archive"
    destination = paths.derived / source.name.replace("pass1", "pass2", 1)
    if scope == "prefix":
        sheets = destination / "coding_sheets" / "DEMO_prefix"
        keys = destination / "coding_keys" / "DEMO_prefix"
    else:
        sheets = paths.derived / "coding_sheets"
        keys = paths.derived / "coding_keys"
    private_path(sheets, project)
    private_path(keys, project)
    names = load_roster(project)["topicality"]
    person, = names.values()
    window = load_pass1(project)
    settings = Settings.load(project, window)
    late_date = window.window_end - timedelta(days=settings.late_days - 1)
    late_start = int(late_date.strftime("%Y%m%d")) * 10000
    spill_root = paths.derived / "tmp"
    spill_root.mkdir(parents=True, exist_ok=True)
    progress(f"{scope_text}: validated pass-1 reuse key {manifest['reuse_key']} across {len(files['posts']):,} chunks")
    timings = {}

    def phase(name, function, *args):
        tick = perf_counter()
        result = function(*args)
        timings[name] = round(perf_counter() - tick, 3)
        progress(f"{name}: {timings[name]:.2f} s")
        return result

    with run_lock(destination), TemporaryDirectory(prefix="wtad-pass2-", dir=spill_root) as scratch_dir:
        check_topicality_templates(sheets)
        if scope == "full" and any(return_path(coding_paths(paths, project), person, "topicality", topic,
                                               required=False, warn=False) for topic in TOPICS):
            raise ValueError("Archive the existing topicality return and its matching key before regenerating Pass 2")
        scratch = Path(scratch_dir)
        staged_sheets, staged_keys = scratch / "sheets", scratch / "keys"
        staged_sheets.mkdir()
        staged_keys.mkdir()
        config = {"memory_limit": f"{settings.memory_gb}GB", "threads": settings.threads,
                  "temp_directory": str(scratch / "spill"), "preserve_insertion_order": "false"}
        with measure_scratch(scratch) as peaks, duckdb.connect(str(scratch / "pass2.duckdb"), config=config) as db:
            attrition, deciding, diagnostics = build_population(db, files, manifest["row_counts"]["actions"],
                                                                settings, window, late_start, phase)
            interfaces = [path for topic in TOPICS for path in export_interfaces(db, scratch, topic)]
            secret = coding_secret(keys / "display_id_hmac.key", staged_keys / "display_id_hmac.key")
            samples = phase("coding_sample", export_coding, db, staged_sheets, staged_keys, settings, secret, names)
            trace_rows = trace_sample(db, settings)
            reposts, examples = phase("repost_hash_check", repost_diagnostics, db, settings)
            write_csv(staged_sheets / "repost_text_mismatches.csv",
                      ("kind", "source_post_id", "target_post_id", "carried_text", "original_text"), examples)
            traces = phase("hand_trace", export_traces, db, staged_sheets, trace_rows, settings)
            db.execute("CHECKPOINT")
        metadata = report_metadata(project, source, manifest, settings, window, late_date)
        diagnostics |= {"repost_text_check": reposts,
                             "coding_sheets": samples, "trace_rows": traces, "repost_mismatch_examples": len(examples),
                             "seconds_by_phase": timings, "elapsed_seconds": round(perf_counter() - started, 3),
                             "memory_limit_gb": settings.memory_gb, "peak_process_rss_bytes": peak_rss_bytes(),
                             "sampled_peak_scratch_bytes": peaks["scratch_bytes"],
                             "sampled_peak_duckdb_spill_bytes": peaks["duckdb_spill_bytes"],
                             "private_output_bytes": {
                                 "interfaces": {path.name: path.stat().st_size for path in interfaces},
                                 "coding_sheets": sum(path.stat().st_size for path in staged_sheets.iterdir()),
                                 "coding_keys": sum(path.stat().st_size for path in staged_keys.iterdir()),
                             }}
        manifest_path = destination / "pass2_manifest.json"
        check_topicality_templates(sheets)
        manifest_path.unlink(missing_ok=True)
        sheets.mkdir(parents=True, exist_ok=True)
        keys.mkdir(parents=True, exist_ok=True)
        # Preserve a formerly issued topicality template if its filename has changed.
        supersede(sheets, [path for pattern in ("topicality_*.csv", "*__topicality__*.csv")
                           for path in sheets.glob(pattern) if not (staged_sheets / path.name).exists()])
        for path in interfaces:
            path.replace(destination / path.name)
        for staged, final in ((staged_keys, keys), (staged_sheets, sheets)):
            for path in staged.iterdir():
                path.replace(final / path.name)
        publish_aggregates(project, metadata, diagnostics, attrition, deciding)
        output = metadata | diagnostics
        write_json(manifest_path, output)
    return output, manifest_path
