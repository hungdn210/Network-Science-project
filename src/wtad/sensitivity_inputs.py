"""Prepare owner-side inputs for sensitivity analyses from the archived interfaces."""

from dataclasses import dataclass, field, replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from pyarrow.parquet import ParquetFile

from .analysis_inputs import parquet_rows
from .coding_roster import check_assignment, key_path, load_roster
from .config import load_pass1, load_paths
from .pass1_state import file_sha256, read_json
from .pass2 import Settings as PopulationSettings, manifest_files
from .pass2_tables import export_interfaces, joined_actions, post_index, raw_views, text_populations
from .private_paths import coding_paths
from .stance_eval import CODERS
from .stance_model import METHOD, Thresholds, predict_users
from .stance_sheets import EvidenceSource, Settings, directories
from .stance_workflow import _frozen_model, _model_directory, read_heldout_snapshot

EDGE_COLUMNS = ("actor", "target_author", "layer", "target_post_id")


@dataclass
class SensitivityInputs:
    rows: list
    evidence: dict
    probabilities: dict | None = None
    cutoffs: Thresholds | None = None
    broad: tuple | None = None
    english_sources: set | None = None
    held_out: dict | None = None
    excluded: set | None = None
    missing_action_ceilings: dict | None = None
    input_hashes: dict = field(default_factory=dict)


def _held_out(coding, source, hashes, project):
    _, keys = directories(coding, "heldout", source.topic)
    snapshot = keys / "pre_adjudication.csv"
    if not snapshot.is_file():
        return None
    names = load_roster(project)["heldout"]
    sample = read_json(keys / "sample.json")
    check_assignment(sample, names)
    receipt = keys / "evaluation_receipt.json"
    if receipt.is_file():
        check_assignment(read_json(receipt), names)
    first, pairs = read_heldout_snapshot(coding, source.topic, source.provenance["pass2_manifest_sha256"])
    hashes["held_out_snapshot_sha256"] = file_sha256(snapshot)
    hashes["held_out_coder_A_key_sha256"] = file_sha256(key_path(keys, CODERS[0]))
    if "coder_b_subset" in sample:
        hashes["held_out_coder_B_key_sha256"] = file_sha256(key_path(keys, CODERS[1]))
    return {int(row["user"]): (row["side"], first_label, second_label)
            for row, (first_label, second_label) in zip(first, pairs, strict=True)}


def _archive_inputs(inputs, source, paths, coding, project):
    manifest_path = paths.derived / "pass1/pass1_manifest.json"
    if not manifest_path.is_file():
        return
    manifest = read_json(manifest_path)
    if manifest["scope"] != "full" or manifest["reuse_key"] != source.provenance["pass1_reuse_key"]:
        raise ValueError("Sensitivity inputs require the full Pass 1 run linked to the retained interfaces")
    inputs.input_hashes["linked_pass1_manifest_sha256"] = file_sha256(manifest_path)
    archive = manifest_path.parent
    files = manifest_files(archive, manifest)
    canonical = _model_directory(coding, source.topic) / f"stance_{source.topic}_{METHOD}.parquet"
    receipt = canonical.with_name("predictions.json")
    threshold_config = project / "config/stance_thresholds.toml"
    score = source.stance.resolve() == canonical.resolve() and receipt.is_file()
    if score:
        bindings = read_json(receipt)
        if (bindings["predictions_sha256"] != source.provenance["stance_sha256"]
                or bindings["pass2_manifest_sha256"] != source.provenance["pass2_manifest_sha256"]
                or bindings["thresholds_sha256"] != file_sha256(threshold_config)):
            raise ValueError("The production predictions do not match their frozen inputs")
    window = load_pass1(project)
    settings = PopulationSettings.load(project, window)
    retained_manifest = read_json(source.interactions.with_name("pass2_manifest.json"))
    if retained_manifest.get("anchor_dictionary") != "strict" or settings.anchor_dictionary != "strict":
        raise ValueError("Dictionary sensitivity requires the registered strict anchor")
    late_start = int((window.window_end - timedelta(days=settings.late_days - 1)).strftime("%Y%m%d")) * 10000
    scratch_root = coding.derived / "tmp"
    scratch_root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="wtad-sensitivities-", dir=scratch_root) as directory:
        scratch = Path(directory)
        config = {"memory_limit": f"{settings.memory_gb}GB", "threads": settings.threads,
                  "temp_directory": str(scratch / "spill"), "preserve_insertion_order": "false"}
        with duckdb.connect(str(scratch / "population.duckdb"), config=config) as db:
            raw_views(db, files, settings, window)
            if all("source_post_id" in row for row in inputs.rows):
                inputs.english_sources = _source_english(db, source.interactions)
            if score:
                evidence = EvidenceSource(paths, source.topic, db)
                model_settings = Settings.load(project)
                model, inputs.cutoffs = _frozen_model(coding, source.topic, evidence, model_settings, threshold_config)
                users = [user for user in evidence.users() if user.count]
                inputs.probabilities = {row["user"]: row["probability_a"] for row in predict_users(
                    model, inputs.cutoffs, evidence.capped_distinct_posts(users, model_settings.evidence_cap))}
                inputs.broad = _broad_population(db, settings, late_start, source.topic, scratch,
                                                evidence, model, inputs.cutoffs, model_settings.evidence_cap)


def _source_english(db, interactions):
    # Source IDs in retained authored actions already passed collision and duplicate cleanup.
    return {post for (post,) in db.execute("""
        SELECT DISTINCT p.post_id FROM raw_posts p SEMI JOIN (
            SELECT DISTINCT source_post_id FROM read_parquet(?) WHERE layer IN ('reply', 'quote')
        ) wanted ON p.post_id = wanted.source_post_id
        WHERE p.lang_eng AND NOT p.is_repost
    """, [str(interactions)]).fetchall()}


def _broad_population(db, settings, late_start, topic, scratch, evidence, model, cutoffs, cap):
    post_index(db)
    joined_actions(db)
    text_populations(db, replace(settings, anchor_dictionary="broad"), late_start)
    interactions, users = export_interfaces(db, scratch, topic)
    db.execute("""CREATE OR REPLACE TEMP TABLE stance_users AS
        SELECT "user", authored_topical_posts AS activity, evidence_posts AS n, evidence_post_ids AS ids
        FROM read_parquet(?)""", [str(users)])
    scored = predict_users(model, cutoffs, evidence.capped_distinct_posts(
        [user for user in evidence.users() if user.count >= settings.primary_threshold], cap))
    return list(parquet_rows(interactions, EDGE_COLUMNS)), list(scored)


def load_sensitivity_inputs(source, rows, project, coverage_exclusions):
    paths = load_paths(project)
    coding = coding_paths(paths, project)
    inputs = SensitivityInputs(rows, {row["user"]: len(row["evidence_post_ids"])
                                     for row in parquet_rows(source.users, ("user", "evidence_post_ids"))})
    inputs.held_out = _held_out(coding, source, inputs.input_hashes, project)
    if coverage_exclusions is None:
        default = coding.derived / "diagnostics" / "release_omission_accounts.txt"
        coverage_exclusions = default if default.is_file() else None
    if coverage_exclusions is not None:
        inputs.excluded = {int(line) for line in coverage_exclusions.read_text(encoding="utf-8-sig").splitlines()
                           if line.strip()}
        inputs.input_hashes["coverage_exclusions_sha256"] = file_sha256(coverage_exclusions)
    coverage_report = project / "results/release_gap.json"
    if coverage_report.is_file():
        inputs.missing_action_ceilings = read_json(coverage_report)["maximum_added_actions_by_layer_before_filters"]
        inputs.input_hashes["release_gap_sha256"] = file_sha256(coverage_report)
    _archive_inputs(inputs, source, paths, coding, project)
    return inputs


def retained_rows(source):
    columns = ParquetFile(source.interactions).schema_arrow.names
    return parquet_rows(source.interactions, (*EDGE_COLUMNS, *(key for key in
                        ("flags", "source_post_id", "late_target", "source_english") if key in columns)))
