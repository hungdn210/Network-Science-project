"""Verify predicted minority accounts with two independent human judgements."""

from collections import Counter
from pathlib import Path
from random import Random
import re
from tempfile import TemporaryDirectory

import duckdb

from .analysis_inputs import require_analysis_inputs
from .coding_roster import check_assignment, key_path, legacy_names, load_roster, return_path
from .config import PROJECT_ROOT, load_paths, load_project
from .g2_feasibility import feasible_topology, predicted_minority_sides, prediction_binding
from .pass1_state import file_sha256, read_json, run_lock, write_json
from .private_paths import coding_paths
from .stance_eval import CODERS, SIDES
from .stance_model import POST_SEPARATOR
from .stance_sheets import EvidenceSource, Settings, directories, publish_sample, sample_keys, seed_for
from .stance_workflow import _preserved_labels, _stage_users, heldout_report, read_heldout_snapshot


BATCH_NAME = re.compile(r"verify_[0-9]{4}")


def _prediction_frame(inputs, thresholds):
    binding = prediction_binding(inputs.stance, inputs.topic, thresholds, inputs.provenance["pass2_manifest_sha256"])
    if read_json(inputs.stance.with_name("predictions.json")) != binding:
        raise ValueError("Minority verification requires the canonical frozen predictions.")
    labels = {row["user"]: row["side"] for row in inputs.stance_rows() if row["side"] in SIDES}
    cohort, _, _ = feasible_topology(inputs.interaction_rows(), labels)
    counts = Counter(labels[user] for user in cohort)
    if not cohort:
        raise ValueError("Minority verification requires an eligible common cohort.")
    sides = predicted_minority_sides(counts)
    return {user: labels[user] for user in cohort if labels[user] in sides}, sides, labels, binding


def _heldout(coding, topic, digest, binding, settings, names):
    _, keys = directories(coding, "heldout", topic)
    snapshot = keys / "pre_adjudication.csv"
    if not snapshot.is_file():
        raise ValueError("Archive both original held-out returns with stance-eval --stage heldout first.")
    sample = read_json(keys / "sample.json")
    check_assignment(sample, names)
    receipt = keys / "evaluation_receipt.json"
    if receipt.is_file():
        check_assignment(read_json(receipt), names)
    if "prediction_binding" in sample and sample["prediction_binding"] != binding:
        raise ValueError("Held-out sample does not match the current frozen predictions.")
    first, pairs = read_heldout_snapshot(coding, topic, digest)
    report = heldout_report(topic, first, pairs, settings, sample.get("coder_b_subset"))
    precision = {side: {
        coder: report["classifier"][coder]["inverse_probability_weighted"]["by_side"][side]["precision"]
        for coder in CODERS
    } for side in SIDES}
    hashes = {
        "heldout_snapshot_sha256": file_sha256(snapshot),
        "heldout_key_sha256": file_sha256(key_path(keys, CODERS[0])),
        "heldout_sample_sha256": file_sha256(keys / "sample.json"),
    }
    if "coder_b_subset" in sample:
        hashes["heldout_coder_B_key_sha256"] = file_sha256(key_path(keys, CODERS[1]))
    return first, pairs, precision, hashes


def _verified(keys, pairs, minority):
    counts = Counter()
    for row, (first, second) in zip(keys, pairs, strict=True):
        side = minority.get(int(row["user"]))
        if side is not None and row.get("side", side) != side:
            raise ValueError("Sampled minority predictions differ from the frozen cohort.")
        if side is not None and first == second == side:
            counts[side] += 1
    return counts


def _batches(coding, topic):
    return [stage.name for stage in sorted((coding.derived / "stance_keys").iterdir())
            if BATCH_NAME.fullmatch(stage.name) and (stage / topic / "sample.json").is_file()]


def _write_batch(paths, coding, topic, digest, stage, eligible, binding, settings, size, names):
    users = eligible[:size]
    selected = set(users)
    with TemporaryDirectory(prefix="wtad-verification-", dir=coding.derived) as scratch:
        with duckdb.connect(config={"threads": 4, "memory_limit": "5GB", "temp_directory": scratch}) as db:
            source = EvidenceSource(paths, topic, db)
            frame = [user for user in source.users() if user.user in selected]
            posts = dict(source.capped_distinct_posts(frame, settings.evidence_cap))
    if source.manifest_digest != digest or set(posts) != selected:
        raise ValueError("Verification evidence differs from the frozen Pass 2 frame.")
    rows = [{"user": user, "evidence_ids": [post for post, _ in posts[user]],
             "text": POST_SEPARATOR.join(text for _, text in posts[user]),
             "stratum": "other", "inclusion_probability": len(users) / len(eligible)} for user in users]
    _, keys = directories(coding, stage, topic)
    with run_lock(keys):
        publish_sample(coding, topic, stage, digest, rows,
                       {"prediction_binding": binding, "evidence_cap": settings.evidence_cap},
                       names, settings.seed)
    print(directories(coding, stage, topic)[0])


def run_verification(topic, next_batch_size=None, *, project=PROJECT_ROOT):
    if next_batch_size is not None and next_batch_size < 1:
        raise ValueError("The next verification batch size must be positive.")
    inputs = require_analysis_inputs(topic, project=project, require_g2=True)
    paths = load_paths(project)
    coding = coding_paths(paths, project)
    roster = load_roster(project)
    names = roster["heldout"]
    settings = Settings.load(project)
    thresholds = load_project(project)["validation"]
    target = thresholds["minimum_verified_minority_accounts"]
    precision_floor = thresholds["minimum_held_out_minority_precision"]
    archive_digest = inputs.provenance["pass2_manifest_sha256"]
    minority, sides, labels, binding = _prediction_frame(inputs, project / "config/stance_thresholds.toml")
    heldout, human, precision, heldout_hashes = _heldout(coding, topic, archive_digest, binding, settings, names)
    if any(row["side"] != labels.get(int(row["user"]), "insufficient") for row in heldout):
        raise ValueError("Held-out predictions differ from the frozen predictions.")
    seen = {int(row["user"]) for row in heldout}
    if len(seen) != len(heldout):
        raise ValueError("Held-out verification requires one row per sampled account.")
    totals = _verified(heldout, human, minority)
    heldout_counts = dict(totals)
    excluded = seen | _stage_users(coding, "pilot", archive_digest) | _stage_users(coding, "dev", archive_digest)
    ordered = sorted(minority.keys() - excluded)
    seed = seed_for(settings.seed, topic, "minority_verification")
    Random(seed).shuffle(ordered)
    _, heldout_keys = directories(coding, "heldout", topic)
    with run_lock(heldout_keys / "verification"):
        offset = 0
        pending = None
        batches = _batches(coding, topic)
        snapshot_hashes = {}
        for index, stage in enumerate(batches, 1):
            if stage != f"verify_{index:04d}" or pending:
                raise ValueError("Complete the archived verification batches in order.")
            sheets, keys = directories(coding, stage, topic)
            sample = read_json(keys / "sample.json")
            check_assignment(sample, names)
            if sample.get("prediction_binding") != binding:
                raise ValueError("Verification batch does not match the current frozen predictions.")
            paired_keys = [sample_keys(coding, stage, topic, coder, archive_digest) for coder in CODERS]
            users = {int(row["user"]) for row in paired_keys[0]}
            n = len(paired_keys[0])
            if len(users) != n or users != set(ordered[offset:offset + n]):
                raise ValueError("Verification batch differs from the seeded draw.")
            offset += n
            snapshot = keys / "pre_adjudication.csv"
            if snapshot.is_file() or all(return_path(coding, person, stage, topic, legacy_names(role), sheets,
                                                     required=False, warn=False) for role, person in names.items()):
                pairs = _preserved_labels(coding, stage, topic, paired_keys, snapshot, roster)
                totals.update(_verified(paired_keys[0], pairs, minority))
                snapshot_hashes[stage] = file_sha256(snapshot)
            else:
                pending = stage

        count_pass = all(totals[side] >= target for side in sides)
        measures = [rate["estimate"] for side in sides for rate in precision[side].values()]
        precision_pass = all(value is not None and value >= precision_floor for value in measures)
        if next_batch_size is not None and not count_pass and not pending and offset < len(ordered):
            pending = f"verify_{len(batches) + 1:04d}"
            _write_batch(paths, coding, topic, archive_digest, pending, ordered[offset:], binding,
                         settings, next_batch_size, names)
            offset += min(next_batch_size, len(ordered) - offset)
        result = {
            "topic": topic, "predicted_minority_sides": sides, "seed": seed,
            "heldout_verified": {side: heldout_counts.get(side, 0) for side in sides},
            "total_verified": {side: totals[side] for side in sides},
            "minimum_observed_verified_accounts": min(totals[side] for side in sides),
            "minimum_verified_accounts_per_side": target, "verification_pass": count_pass,
            "heldout_precision": {side: precision[side] for side in sides}, "precision_floor": precision_floor,
            "precision_pass": precision_pass, "passes_final_measurement": count_pass and precision_pass,
            "pending_batch": pending, "unsampled_accounts": len(ordered) - offset,
            "inputs": binding | heldout_hashes | {"supplementary_snapshot_sha256": snapshot_hashes},
        }
        output = heldout_keys / "verification" / "minority_verification.json"
        write_json(output, result)
        from .results_manifest import generation_record

        public = project / "results" / f"stance_validation_{topic}_minority_verification.json"
        public.parent.mkdir(exist_ok=True)
        generation = generation_record(
            project, f"python -m wtad stance-verify --topic {topic}",
            config_names=("project.toml", "stance.toml", "stance_thresholds.toml", "coders.toml"),
            pass2_manifest_sha256=archive_digest, verification_sha256=file_sha256(output),
        )
        write_json(public, result | {"generation": generation})
    print(output)
    return result
