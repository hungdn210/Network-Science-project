"""CLI workflow for private stance coding, frozen thresholds and measurement gates."""

from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from .analysis_freeze import require_g2_freeze
from .analysis_inputs import parquet_rows, require_retained_interfaces, retained_interface_paths
from .coding_roster import (CODERS, LEGACY, assignments, check_assignment, issued_sheet, load_roster, private_path,
                            read_issued_sheet)
from .config import PROJECT_ROOT, load_paths, load_project
from .g2_feasibility import feasible_topology, predicted_minority_sides
from .pass1_state import file_sha256, read_json, run_lock, write_json
from .pass2_sheets import write_csv
from .pass2_text import TOPICS
from .private_paths import coding_paths
from .results_manifest import generation_record
from .stance_eval import DEV_RELIABILITY_STAGE, LABELS, SIDES, gate_g2, gate_input, validation_report
from .stance_model import METHOD, POST_SEPARATOR, Thresholds, develop_classifier, fit_classifier, predict_users
from .stance_sheets import (SHEET_FIELDS, EvidenceSource, Settings, check_reissue, completed_labels, directories, pilot_sample,
                            publish_sample, ready_sample, sample_keys, seed_for, split_development, user_sample)

STANCE_SCHEMA = pa.schema([("user", pa.int64()), ("side", pa.string()), ("confidence", pa.float64()),
                           ("evidence_ids", pa.list_(pa.int64()))])


def _model_directory(paths, topic):
    return paths.derived / "stance_keys" / "model" / topic


def _stage_users(paths, stage, digest):
    if stage == "dev":
        return {int(row["user"]) for topic in TOPICS
                if (directories(paths, stage, topic)[1] / "sample.json").is_file()
                for _, keys in _development_samples(paths, topic, digest) for row in keys}
    return {int(row["user"]) for topic in TOPICS
            for row in sample_keys(paths, stage, topic, CODERS[0], digest)}


def _development_samples(paths, topic, source_digest=None):
    """Load the coder A keys, including a linked reliability subset when present."""
    _, directory = directories(paths, "dev", topic)
    sample = read_json(directory / "sample.json")
    source_digest = sample["pass2_manifest_sha256"] if source_digest is None else source_digest
    remainder = sample_keys(paths, "dev", topic, CODERS[0], source_digest)
    samples = [("dev", remainder)]
    expected = sample.get("reliability_sample_sha256")
    if expected is not None:
        _, reliability = directories(paths, DEV_RELIABILITY_STAGE, topic)
        if file_sha256(reliability / "sample.json") != expected:
            raise ValueError("The reliability subset does not belong to this development sample")
        subset = sample_keys(paths, DEV_RELIABILITY_STAGE, topic, CODERS[0], source_digest)
        samples.append((DEV_RELIABILITY_STAGE, subset))
    users = [int(row["user"]) for _, keys in samples for row in keys]
    if len(users) != len(set(users)):
        raise ValueError("Development users must appear on exactly one coder A sheet")
    return samples


def _development_labels(paths, topic, source_digest=None, *, roster=None):
    roster = load_roster() if roster is None else roster
    keyed = {}
    for stage, keys in _development_samples(paths, topic, source_digest):
        _, directory = directories(paths, stage, topic)
        names = assignments(stage, roster)
        check_assignment(read_json(directory / "sample.json"), names)
        receipt = directory / "evaluation_receipt.json"
        if receipt.is_file():
            check_assignment(read_json(receipt), names)
        if not keys:
            continue
        snapshot = directory / "pre_adjudication.csv"
        if stage == DEV_RELIABILITY_STAGE and snapshot.is_file():
            labels = {row["display_id"]: a for row, (a, _) in zip(keys, _read_snapshot(snapshot, keys), strict=True)}
        else:
            labels = completed_labels(paths, stage, topic, CODERS[0], keys, roster)
        keyed.update((int(row["user"]), (row, labels[row["display_id"]])) for row in keys)
    return keyed


def _development_data(keyed, source, settings):
    users = [user for user in source.users() if user.user in keyed and user.count >= source.threshold]
    rows = []
    for user, posts in source.posts(users, cap=settings.evidence_cap):
        key, label = keyed[user]
        if [post for post, _ in posts] != json.loads(key["evidence_ids"]):
            raise ValueError("Development evidence IDs changed after the sheet was generated")
        rows.append({"user": user, "text": POST_SEPARATOR.join(text for _, text in posts),
                     "label": label})
    if len(rows) != len(keyed):
        raise ValueError("Development users changed after the sheet was generated")
    return rows


def _development_digest(rows, source_digest):
    from sklearn import __version__ as sklearn_version

    digest = sha256(source_digest.encode())
    for name in ("config/stance.toml", "config/propositions_v0.toml", "docs/codebook_v0.md", "src/wtad/stance_model.py"):
        contents = (PROJECT_ROOT / name).read_bytes()
        if name == "config/stance.toml":
            # Keep previously frozen development digests valid when only the held-out allocation changes.
            contents = b"".join(line for line in contents.splitlines(keepends=True)
                                if line.partition(b"=")[0].strip() != b"heldout_coder_b_share")
        digest.update(sha256(contents).digest())
    digest.update(sklearn_version.encode())
    for row in rows:
        digest.update(json.dumps(row, sort_keys=True).encode())
    return digest.hexdigest()


def _fit(paths, topic, source, settings):
    keyed = _development_labels(paths, topic, source.manifest_digest)
    rows = _development_data(keyed, source, settings)
    thresholds, report = develop_classifier(rows, seed=settings.seed, outer_folds=settings.outer_folds,
                                            calibration_folds=settings.calibration_folds,
                                            bootstrap_draws=settings.bootstrap_draws)
    digest = _development_digest(rows, source.manifest_digest)
    directory = _model_directory(paths, topic)
    with run_lock(directory):
        proposal = directory / "threshold_proposal.toml"
        proposal.write_text(f'[{topic}]\nstatus = "proposed"\nb_max = {thresholds.b_max}\n'
                            f'a_min = {thresholds.a_min}\ndevelopment_sha256 = "{digest}"\n', encoding="utf-8")
        write_json(directory / "development.json", {"topic": topic, **report,
                   "development_labels_sha256": _label_digest(keyed)})
    print(f"{topic} development thresholds proposed: B <= {thresholds.b_max:.2f}, A >= {thresholds.a_min:.2f}")
    print(proposal)


def _approved_thresholds(topic, config_path):
    with config_path.open("rb") as stream:
        approved = tomllib.load(stream).get(topic, {})
    if approved.get("status") != "frozen":
        raise ValueError(f"Freeze the development thresholds for {topic} before generating predictions")
    return approved


def _frozen_model(paths, topic, source, settings, config_path):
    approved = _approved_thresholds(topic, config_path)
    rows = _development_data(_development_labels(paths, topic, source.manifest_digest), source, settings)
    if approved.get("development_sha256") != _development_digest(rows, source.manifest_digest):
        raise ValueError("Frozen thresholds do not match this development run and coding protocol")
    thresholds = Thresholds(approved["b_max"], approved["a_min"])
    return fit_classifier(rows, seed=settings.seed, calibration_folds=settings.calibration_folds), thresholds


def _publish_predictions(paths, topic, predictions, provenance):
    directory = _model_directory(paths, topic)
    with run_lock(directory):
        final = directory / f"stance_{topic}_{METHOD}.parquet"
        temporary = final.with_suffix(".tmp")
        pq.write_table(pa.Table.from_pylist(predictions, schema=STANCE_SCHEMA), temporary)
        temporary.replace(final)
        write_json(directory / "predictions.json", provenance | {"predictions_sha256": file_sha256(final)})
    return final


def _predict(paths, topic, source, settings, config_path, users):
    digest = file_sha256(config_path)
    model, thresholds = _frozen_model(paths, topic, source, settings, config_path)
    eligible = [user for user in users if user.count >= source.threshold]
    predictions = {row["user"]: row for row in predict_users(
        model, thresholds, source.capped_distinct_posts(eligible, settings.evidence_cap))}
    if digest != file_sha256(config_path):
        raise ValueError("The approved thresholds changed while scoring the stance frame")
    output = _publish_predictions(paths, topic, [
        predictions.get(user.user, {"user": user.user, "side": "insufficient", "confidence": None,
                                    "evidence_ids": []}) for user in users],
        {"topic": topic, "pass2_manifest_sha256": source.manifest_digest, "thresholds_sha256": digest})
    print(output)
    return predictions, thresholds


def _make_sample(paths, topic, stage, source, settings, config_path, roster, *, source_paths):
    _, keys = directories(paths, stage, topic)
    names = assignments(stage, roster)
    digest = source.manifest_digest
    ready = ready_sample(paths, stage, topic, names, digest)
    if ready and stage == "dev":
        _, subset_keys = directories(paths, DEV_RELIABILITY_STAGE, topic)
        ready = (ready_sample(paths, DEV_RELIABILITY_STAGE, topic, assignments(DEV_RELIABILITY_STAGE, roster), digest)
                 and read_json(keys / "sample.json").get("reliability_sample_sha256")
                 == file_sha256(subset_keys / "sample.json"))
    if ready:
        if stage == "heldout":
            subset = read_json(keys / "sample.json").get("coder_b_subset", {})
            if (subset.get("share") != settings.heldout_coder_b_share
                    or "predicted_minority_sides" not in subset):
                print(f"{topic} heldout: preserving the existing allocation and its original keys")
        print(f"{topic} {stage}: existing named sheets")
        return
    check_reissue(paths, stage, topic, names)
    predictions = None
    if stage == "pilot":
        rows, summary = pilot_sample(source, topic, settings, PROJECT_ROOT)
    else:
        users = source.users()
        eligible = [user for user in users if user.count >= source.threshold]
        excluded = _stage_users(paths, "pilot", source.manifest_digest)
        if stage == "heldout":
            excluded.update(_stage_users(paths, "dev", source.manifest_digest))
            predictions, thresholds = _predict(paths, topic, source, settings, config_path, users)
        rows, summary = user_sample(source, topic, stage, settings,
                                    [user for user in eligible if user.user not in excluded], predictions)
        summary["eligible_users_excluded_from_sampling"] = sum(user.user in excluded for user in eligible)
        if predictions is not None:
            summary["classifier"] = {"method": METHOD, "b_max": thresholds.b_max, "a_min": thresholds.a_min}
            summary["prediction_binding"] = read_json(_model_directory(paths, topic) / "predictions.json")
    if stage == "dev":
        size = load_project()["thresholds"]["minimum_development_reliability_users"]
        if type(size) is not int or size < 60:
            raise ValueError("The development reliability sample requires a minimum of 60 users")
        seed = seed_for(settings.seed, topic, DEV_RELIABILITY_STAGE)
        rows, subset = split_development(rows, size, seed)
        _, reliability = directories(paths, DEV_RELIABILITY_STAGE, topic)
        with run_lock(reliability):
            reliability_names = assignments(DEV_RELIABILITY_STAGE, roster)
            check_reissue(paths, DEV_RELIABILITY_STAGE, topic, reliability_names)
            frame_size = len(rows) + len(subset)
            publish_sample(paths, topic, DEV_RELIABILITY_STAGE, source.manifest_digest, subset,
                           {"seed": seed, "development_frame_users": frame_size,
                            "posts_shown": sum(len(row["evidence_ids"]) for row in subset)}, reliability_names,
                           settings.seed)
            manifest = reliability / "sample.json"
            summary["reliability_sample_sha256"] = file_sha256(manifest)
            print(f"{topic} {DEV_RELIABILITY_STAGE}: {len(subset)} rows per coder")
            print(manifest)
    if stage == "heldout":
        interactions, _, _, retained_digest, _ = require_retained_interfaces(source_paths, topic)
        if retained_digest != digest:
            raise ValueError("The retained interactions and held-out evidence must come from the same Pass 2 run")
        binary = {user: row["side"] for user, row in predictions.items() if row["side"] in SIDES}
        cohort, _, _ = feasible_topology(
            parquet_rows(interactions, ("actor", "target_author", "layer", "target_post_id")), binary)
        if not cohort:
            raise ValueError("Held-out minority allocation requires an eligible common cohort")
        minority_sides = predicted_minority_sides(Counter(binary[user] for user in cohort))
        publish_sample(paths, topic, stage, digest, rows, summary, names, settings.seed,
                       coder_b_share=settings.heldout_coder_b_share, minority_sides=minority_sides)
        strata = read_json(keys / "sample.json")["coder_b_subset"]["strata"]
        print(f"{topic} heldout: {len(rows)} coder_A rows, {sum(s['drawn'] for s in strata.values())} coder_B rows")
    else:
        publish_sample(paths, topic, stage, digest, rows, summary, names, settings.seed)
        print(f"{topic} {stage}: {len(rows)} rows per coder")
    print(keys / "sample.json")


def _matched_keys(stage, keys, subset):
    # Pilot statements are identified by post. Both other stages pair by user.
    def item(row):
        return json.loads(row["evidence_ids"])[0] if stage == "pilot" else int(row["user"])

    first, second = keys
    other = {item(row): row for row in second}
    primary = {item(row) for row in first}
    if (len(other) != len(second) or len(primary) != len(first) or not other.keys() <= primary
            or (subset is None and other.keys() != primary)):
        raise ValueError("The coder keys disagree about membership in the sample")
    matched = [other.get(item(row)) for row in first]
    fields = ("user", "evidence_ids", "stratum", "inclusion_probability")
    if stage == "heldout":
        fields += ("probability_a", "side")
    if any(any(row[field] != match[field] for field in fields)
           for row, match in zip(first, matched, strict=True) if match is not None):
        raise ValueError("The two coder keys disagree about a sampled item")
    if subset is not None:
        population, drawn = (Counter(row["stratum"] for row in key) for key in keys)
        strata = subset["strata"]
        if population.keys() != strata.keys() or any(
                population[name] != summary["population"] or drawn[name] != summary["drawn"]
                or not 0 <= summary["inclusion_probability"] <= 1
                or (summary["inclusion_probability"] == 0 and drawn[name] != 0)
                for name, summary in strata.items()):
            raise ValueError("The held-out coder keys disagree with the second coding allocation")
    return matched


def _paired_labels(paths, stage, topic, keys, matched, roster):
    labels = [completed_labels(paths, stage, topic, coder, key, roster)
              for coder, key in zip(CODERS, keys, strict=True)]
    return [(labels[0][row["display_id"]], labels[1][match["display_id"]] if match is not None else None)
            for row, match in zip(keys[0], matched, strict=True)]


def _read_snapshot(snapshot, first, matched=None):
    with snapshot.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
    roles = tuple(LEGACY.values()) if set(reader.fieldnames or ()) == {"display_id", *LEGACY.values()} else CODERS
    if ([row.get("display_id") for row in rows] != [row["display_id"] for row in first]
            or any(row.get(roles[0]) not in LABELS for row in rows)):
        raise ValueError("The pre-adjudication snapshot differs from the sample keys or label set")
    pairs = [(row[roles[0]], row.get(roles[1]) or None) for row in rows]
    paired = [True] * len(first) if matched is None else [row is not None for row in matched]
    if any((label not in LABELS if expected else label is not None)
           for (_, label), expected in zip(pairs, paired, strict=True)):
        raise ValueError("The pre-adjudication snapshot differs from the sample keys or label set")
    return pairs


def read_heldout_snapshot(paths, topic, source_digest):
    _, directory = directories(paths, "heldout", topic)
    subset = read_json(directory / "sample.json").get("coder_b_subset")
    first = sample_keys(paths, "heldout", topic, CODERS[0], source_digest)
    matched = None
    if subset is not None:
        second = sample_keys(paths, "heldout", topic, CODERS[1], source_digest)
        matched = _matched_keys("heldout", (first, second), subset)
    return first, _read_snapshot(directory / "pre_adjudication.csv", first, matched)


def _preserved_labels(paths, stage, topic, keys, snapshot, roster):
    first = keys[0]
    names = assignments(stage, roster)
    manifest = snapshot.parent / "sample.json"
    sample = read_json(manifest)
    check_assignment(sample, names)
    matched = _matched_keys(stage, keys, sample.get("coder_b_subset"))
    receipt = snapshot.parent / "evaluation_receipt.json"
    if receipt.is_file():
        check_assignment(read_json(receipt), names)
    if snapshot.is_file():
        pairs = _read_snapshot(snapshot, first, matched)
    else:
        pairs = _paired_labels(paths, stage, topic, keys, matched, roster)
        with TemporaryDirectory(dir=snapshot.parent) as scratch:
            staged = Path(scratch) / snapshot.name
            write_csv(staged, ("display_id", *CODERS), [
                {"display_id": row["display_id"], **dict(zip(CODERS, pair, strict=True))}
                for row, pair in zip(first, pairs, strict=True)])
            staged.replace(snapshot)
    write_json(receipt, {"stage": stage, "topic": topic, "coder_names": names,
                         "labels_sha256": file_sha256(snapshot), "sample_sha256": file_sha256(manifest)})
    return pairs


def evaluate_sheets(paths, topic, stage, settings, *, roster=None):
    roster = load_roster() if roster is None else roster
    if stage == "dev":
        stage = DEV_RELIABILITY_STAGE
        if len(_development_samples(paths, topic)) != 2:
            raise ValueError("G2 requires development sheets with a linked double-coded subset")
    _, directory = directories(paths, stage, topic)
    manifest = directory / "sample.json"
    if not manifest.is_file():
        raise ValueError(f"Missing stance sample manifest: {manifest}")
    with run_lock(directory):
        report = _evaluate_sample(paths, topic, stage, settings, roster, directory)
    return report


def heldout_report(topic, first, pairs, settings, subset):
    design = {"strata": [row["stratum"] for row in first],
              "probabilities": [float(row["inclusion_probability"]) for row in first]}
    probabilities_b = None if subset is None else [
        subset["strata"][row["stratum"]]["inclusion_probability"]
        for row, (_, second) in zip(first, pairs, strict=True) if second is not None]
    report = validation_report(*zip(*pairs, strict=True), topic=topic, stage="heldout", draws=settings.bootstrap_draws,
                               seed=settings.seed, design=design, predictions=[row["side"] for row in first],
                               coder_b_probabilities=probabilities_b)
    if subset is not None:
        unsupported = sorted(name for name, info in subset["strata"].items() if info["inclusion_probability"] == 0)
        if unsupported:
            report["coder_b_zero_probability_strata"] = unsupported
    return report


def _write_disagreements(paths, directory, stage, topic, names, disagreements):
    output = private_path(directory / "disagreements.csv")
    if output.exists():
        return  # Keep Harry's notes alongside the immutable pre-adjudication pairs.
    fields = ("display_id", "text", *(f"label_{names[role]}" for role in CODERS), "disagreement_type", "harry_note")
    evidence = {}
    if disagreements:
        sheets, _ = directories(paths, stage, topic)
        template = issued_sheet(paths, names[CODERS[0]], stage, topic, sheets, f"{LEGACY[CODERS[0]]}.csv")
        if template is None:
            raise ValueError(f"Missing issued sheet for {stage} {topic} disagreement review")
        evidence = {row["display_id"]: row["text"] for row in read_issued_sheet(template, SHEET_FIELDS, ("label",))}
        if any(display_id not in evidence for display_id, _, _ in disagreements):
            raise ValueError("The issued sheet does not match the disagreement display IDs")
    kinds = ("within non-side", "side vs non-side", "side vs side")
    review = sorted(disagreements, key=lambda item: -(int(item[1] in SIDES) + int(item[2] in SIDES)))
    rows = [dict(zip(fields, (display_id, evidence[display_id], a, b,
                              kinds[int(a in SIDES) + int(b in SIDES)], ""), strict=True))
            for display_id, a, b in review]
    with TemporaryDirectory(dir=directory) as scratch:
        staged = Path(scratch) / output.name
        write_csv(staged, fields, rows)
        staged.replace(output)


def _evaluate_sample(paths, topic, stage, settings, roster, directory):
    keys = [sample_keys(paths, stage, topic, coder) for coder in CODERS]
    first = keys[0]
    pairs = _preserved_labels(paths, stage, topic, keys, directory / "pre_adjudication.csv", roster)
    if stage == "heldout":
        subset = read_json(directory / "sample.json").get("coder_b_subset")
        report = heldout_report(topic, first, pairs, settings, subset)
    else:
        report = validation_report(*zip(*pairs, strict=True), topic=topic, stage=stage,
                                   draws=settings.bootstrap_draws, seed=settings.seed)
    disagreements = [(row["display_id"], a, b) for row, (a, b) in zip(first, pairs, strict=True)
                     if b is not None and a != b]
    adjudication = directory / "adjudication.csv"
    if not adjudication.exists():
        write_csv(adjudication, ("display_id", *CODERS, "adjudicated_label"), [
            {"display_id": display_id, CODERS[0]: a, CODERS[1]: b, "adjudicated_label": ""}
            for display_id, a, b in disagreements])
    if stage in ("pilot", DEV_RELIABILITY_STAGE):
        _write_disagreements(paths, directory, stage, topic, assignments(stage, roster), disagreements)
    write_json(private_path(directory / "evaluation.json"), report)
    agreement = report["agreement"]["unweighted"]
    kappa_name = "kappa"
    if stage == "heldout":
        agreement = report["agreement"][report["agreement"]["primary"]]
        kappa_name = "weighted kappa"
    elif stage == DEV_RELIABILITY_STAGE:
        agreement = report["agreement"]["collapsed"]["unweighted"]
    kappa = agreement["cohens_kappa"]["estimate"]
    summary = f"{kappa_name}={kappa}" if kappa is not None else f"{kappa_name} suppressed by the category-count rule"
    if stage in ("pilot", DEV_RELIABILITY_STAGE):
        print(f"{topic} {stage}: {agreement['sample_size']} paired labels, {len(disagreements)} disagreements, {summary}")
    else:
        print(f"{topic} {stage}: {agreement['sample_size']} paired labels, {summary}")
        print(directory / "evaluation.json")
    return report


def _label_digest(keyed):
    return sha256(json.dumps(keyed, sort_keys=True).encode()).hexdigest()


def read_gate(paths, topic):
    roster = load_roster()
    _, directory = directories(paths, DEV_RELIABILITY_STAGE, topic)
    for filename in ("sample.json", "evaluation_receipt.json"):
        receipt = directory / filename
        if receipt.is_file():
            check_assignment(read_json(receipt), roster[DEV_RELIABILITY_STAGE])
    gate_receipt = directory / "gate_g2_receipt.json"
    if gate_receipt.is_file():
        record = read_json(gate_receipt)
        check_assignment(record, roster[DEV_RELIABILITY_STAGE])
        if record.get("training_coder_names", roster["dev_training"]) != roster["dev_training"]:
            raise ValueError("The training coder assignment differs from the saved G2 decision")
    return read_json(directory / "gate_g2.json")


def evaluate_gate(paths, topic, feasibility, settings, *, source=None, thresholds=None):
    roster = load_roster()
    _, directory = directories(paths, DEV_RELIABILITY_STAGE, topic)
    if not (directory / "pre_adjudication.csv").is_file():
        raise ValueError("Archive the two development returns with stance-eval --stage dev before running G2")
    rules = load_project()["thresholds"]
    if source is not None:
        require_g2_freeze(PROJECT_ROOT / "analysis_plan.md", rules["status"])
    if feasibility is None:
        from .stance_eval import development_reliability

        report = evaluate_sheets(paths, topic, "dev", settings, roster=roster)
        criterion = development_reliability(gate_input(report, None), rules)
        if criterion["pass"]:
            raise ValueError("Development reliability passed. Supply --feasibility to complete G2.")
        result = {"topic": topic, "qualifies": False, "threshold_status": rules["status"],
                  "criteria": {"development_reliability": criterion}}
        with run_lock(directory):
            write_json(directory / "gate_g2.json", result)
            write_json(directory / "gate_g2_receipt.json", {"coder_names": roster[DEV_RELIABILITY_STAGE]})
        print(directory / "gate_g2.json")
        return result
    fit = _model_directory(paths, topic) / "development.json"
    if not fit.is_file():
        raise ValueError("Generate the grouped development predictions with stance-fit before running G2")
    development = read_json(fit)
    if (development.get("topic") != topic or "grouped_oof_precision" not in development
            or development.get("development_labels_sha256") != _label_digest(
                _development_labels(paths, topic, roster=roster))):
        raise ValueError("Rerun stance-fit on the original development labels before running G2")
    if source is not None:
        from .g2_feasibility import read_feasibility

        _approved_thresholds(topic, thresholds)
        data = read_feasibility(feasibility, source, _model_directory(paths, topic), topic, thresholds)
    else:
        data = read_json(feasibility)
    report = evaluate_sheets(paths, topic, "dev", settings, roster=roster)
    result = gate_g2(gate_input(report, development["grouped_oof_precision"]), data)
    with run_lock(directory):
        write_json(directory / "gate_g2.json", result)
        write_json(directory / "gate_g2_receipt.json", {"coder_names": roster[DEV_RELIABILITY_STAGE],
                                                       "training_coder_names": roster["dev_training"]})
    print(directory / "gate_g2.json")
    return result


def publish_gate(project, paths, topic, report, command, feasibility=None):
    _, keys = directories(paths, DEV_RELIABILITY_STAGE, topic)
    generation = generation_record(
        project, command, config_names=("project.toml", "stance.toml", "coders.toml"),
        gate_sha256=file_sha256(keys / "gate_g2.json"),
        feasibility_sha256=file_sha256(feasibility) if feasibility else None,
    )
    write_json(project / "results" / f"g2_{topic}.json", report | {"generation": generation})


def run_cli(args):
    if args.target == "stance":
        from .stance_synthetic import run_synthetic

        run_synthetic()
        return
    source_paths = load_paths()
    paths = coding_paths(source_paths)
    private_directories = (paths.derived, paths.derived / "stance_sheets", paths.derived / "stance_keys")
    if any(path.resolve().is_relative_to(PROJECT_ROOT) for path in private_directories):
        raise ValueError("Set WTAD_DATA_ROOT to a private location outside the repository")
    settings = Settings.load()
    roster = load_roster()
    if args.target == "stance-eval":
        report = evaluate_sheets(paths, args.topic, args.stage, settings, roster=roster)
        if args.publish:
            stage = DEV_RELIABILITY_STAGE if args.stage == "dev" else args.stage
            _, keys = directories(paths, stage, args.topic)
            filename = f"stance_validation_{args.topic}_{args.stage}.json"
            command = f"python -m wtad stance-eval --stage {args.stage} --topic {args.topic} --publish"
            generation = generation_record(
                PROJECT_ROOT, command, config_names=("stance.toml", "coders.toml"),
                sample_sha256=file_sha256(keys / "sample.json"),
                labels_sha256=file_sha256(keys / "pre_adjudication.csv"),
            )
            write_json(PROJECT_ROOT / "results" / filename, report | {"generation": generation})
    elif args.target == "gate-g2":
        report = evaluate_gate(paths, args.topic, args.feasibility, settings, source=source_paths,
                               thresholds=args.thresholds)
        command = f"python -m wtad gate-g2 --topic {args.topic}"
        publish_gate(PROJECT_ROOT, paths, args.topic, report,
                     command + (" --feasibility <private receipt>" if args.feasibility else ""), args.feasibility)
    elif args.target == "g2-feasibility":
        from .g2_feasibility import write_feasibility

        write_feasibility(source_paths, _model_directory(paths, args.topic), args.topic, args.thresholds)
    else:
        if args.target == "stance-sheets" and args.stage == "heldout" and args.topic is None:
            raise ValueError("--stage heldout requires --topic")
        manifest, _, _ = retained_interface_paths(source_paths, args.topic or TOPICS[0])
        if not manifest.is_file():
            raise ValueError(f"Missing pass-2 manifest: {manifest}")
        if args.target == "stance-fit":
            _development_labels(paths, args.topic, file_sha256(manifest))
        elif args.target == "stance-predict" or args.stage == "heldout":
            _approved_thresholds(args.topic, args.thresholds)
        paths.derived.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="wtad-stance-query-", dir=paths.derived) as scratch:
            config = {"threads": 4, "memory_limit": "5GB", "temp_directory": scratch}
            for topic in (args.topic,) if args.topic else TOPICS:
                with duckdb.connect(config=config) as db:
                    source = EvidenceSource(source_paths, topic, db)
                    if settings.evidence_cap < source.threshold:
                        raise ValueError("The stance evidence cap must be at least the pass-2 evidence threshold")
                    if args.target == "stance-fit":
                        _fit(paths, topic, source, settings)
                    elif args.target == "stance-predict":
                        _predict(paths, topic, source, settings, args.thresholds, source.users())
                    else:
                        _, keys = directories(paths, args.stage, topic)
                        with run_lock(keys):
                            _make_sample(paths, topic, args.stage, source, settings, args.thresholds, roster,
                                         source_paths=source_paths)
