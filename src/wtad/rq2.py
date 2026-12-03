"""Sample retained interaction events and manage private blind RQ2 coding."""

import csv
from hashlib import sha256
import hmac
from pathlib import Path
from random import Random
import re
import secrets
from tempfile import TemporaryDirectory
import tomllib

import duckdb

from .analysis_freeze import has_frozen_marker, require_topic_decision
from .coding_roster import (CODERS, LEGACY, check_assignment, has_labels, key_path, legacy_names, load_roster,
                            return_path, sheet_name, supersede)
from .coding_subset import stratified_subset, valid_share
from .config import PROJECT_ROOT, load_paths
from .pass1_state import file_sha256, read_json, run_lock, write_json
from .pass2_sheets import query_rows, spreadsheet_text, write_csv
from .pass2_text import TOPICS
from .private_paths import coding_paths
from .proximity import PRIMARY
from .stance_eval import LABELS as STANCE_LABELS
from .stance_sheets import seed_for

SEED = 20261210
CELLS = ("reply:A→B", "reply:B→A", "quote:A→B", "quote:B→A", "reply:within", "quote:within")
CROSS_CELLS, WITHIN_CELLS = CELLS[:4], CELLS[4:]
VARIABLES = {
    "position": ("agreement/support", "disagreement/rebuttal", "information-seeking", "other", "unclear"),
    "hostility": ("yes", "no", "unclear"),
    "context_sufficient": ("yes", "no"),
}
SHEET_FIELDS = ("display_id", "layer", "actor_text", "target_text", "recovery_status", *VARIABLES, "notes")
KEY_FIELDS = ("display_id", "cell", "inclusion_probability", "layer", "source_post_id", "target_post_id",
              "actor", "target_author", "recovery_status", "actor_text_status")
IDENTIFIER = re.compile(
    r"(?:https?://|www\.|at://|bsky\.app/)[^\s<>\"']+|\bdid:[a-z\d]+:[\w.:%-]+|"
    r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|"
    r"@@\d+|(?<![\w@])@[\w-]+(?:\.[\w-]+)*|\b[\w.-]+\.bsky\.social\b", re.IGNORECASE,
)


def frozen_plan(project):
    path = project / "analysis_plan.md"
    contents = path.read_bytes() if path.is_file() else b""
    if not has_frozen_marker(contents.decode("utf-8-sig")):
        raise RuntimeError("Real RQ2 requires an affirmative FROZEN marker in analysis_plan.md and stance labels.")
    return sha256(contents).hexdigest()


def load_coder_b_share(project=PROJECT_ROOT):
    with (project / "config/rq2.toml").open("rb") as stream:
        share = tomllib.load(stream).get("rq2_coder_b_share")
    if not valid_share(share):
        raise ValueError("config/rq2.toml requires rq2_coder_b_share in (0, 1]")
    return share


def stance_path(paths, topic):
    from .stance_model import METHOD

    return paths.derived / "stance_keys" / "model" / topic / f"stance_{topic}_{METHOD}.parquet"


def directories(paths, topic):
    sheets, keys = (paths.derived / name / topic for name in ("rq2_sheets", "rq2_keys"))
    if any(path.resolve().is_relative_to(PROJECT_ROOT) for path in (sheets, keys)):
        raise ValueError("RQ2 sheets and keys require private storage outside the repository")
    return sheets, keys


def retained_source(paths, topic):
    directory = paths.derived / "pass2"
    manifest_path = directory / "pass2_manifest.json"
    manifest = read_json(manifest_path)
    if manifest.get("scope") != "full" or manifest.get("source_directory") != "pass1":
        raise ValueError("RQ2 requires the full-archive pass-2 retained interactions")
    interactions = directory / f"interactions_{topic}.parquet"
    sizes = manifest["private_output_bytes"]["interfaces"]
    if sizes.get(interactions.name) != interactions.stat().st_size:
        raise ValueError("The retained interactions interface differs from its pass-2 manifest")
    return interactions, manifest, file_sha256(manifest_path)


def authored_chunks(paths, pass2_manifest):
    directory = paths.derived / "pass1"
    manifest = read_json(directory / "pass1_manifest.json")
    reuse_key = pass2_manifest.get("pass1_reuse_key")
    if not reuse_key or manifest.get("scope") != "full" or manifest.get("reuse_key") != reuse_key:
        raise ValueError("RQ2 requires the full pass-1 authored text linked by pass 2")
    chunks = []
    for item in sorted(manifest["member_ranges"].values(), key=lambda entry: entry["member_range"][0]):
        info = item["files"]["authored_text"]
        name = info["name"]
        if Path(name).name != name or not name.endswith(".parquet"):
            raise ValueError("Invalid authored-text chunk name")
        chunk = directory / "authored_text" / name
        if chunk.stat().st_size != info["bytes"]:
            raise ValueError("An authored-text chunk differs from its manifest")
        chunks.append(str(chunk))
    if not chunks:
        raise ValueError("No completed authored-text chunks")
    return chunks


def _prepare_frame(db, interactions, stance, proximity=None, users=None, minimum=None):
    db.execute('''CREATE TEMP TABLE sides AS
        SELECT "user", side, confidence, evidence_ids FROM read_parquet(?)''', [str(stance)])
    total, unique, invalid, binary = db.execute('''
        SELECT count(*), count(DISTINCT "user"),
               count(*) FILTER (WHERE side IS NULL OR side NOT IN (SELECT unnest(?))),
               count(*) FILTER (WHERE side IN ('A', 'B')) FROM sides
    ''', [list(STANCE_LABELS)]).fetchall()[0]
    if total != unique or invalid or not binary:
        raise ValueError("RQ2 needs a valid stance interface with unique users and at least one A/B label")
    overlap_joins, overlap_suffix, inputs = "", "", [str(interactions)]
    if proximity is not None:
        db.execute('''DELETE FROM sides WHERE "user" NOT IN
            (SELECT "user" FROM read_parquet(?) WHERE evidence_posts >= ?)''', [str(users), minimum])
        overlap_joins = "JOIN read_parquet(?) p USING (actor, target_author)"
        overlap_suffix = f", ':', p.{PRIMARY}"
        inputs.append(str(proximity))
    overlap_filter = f"AND p.{PRIMARY} IS NOT NULL" if proximity is not None else ""
    # The pass-2 export is already filtered on evidence IDs and exact-copy hashes across topics.
    db.execute(f'''CREATE TEMP TABLE frame AS
        SELECT i.layer, i.source_post_id, i.target_post_id, i.actor, i.target_author,
               concat(i.layer, ':', CASE WHEN a.side = t.side THEN 'within'
                           ELSE concat(a.side, '→', t.side) END{overlap_suffix}) AS cell
        FROM read_parquet(?) i JOIN sides a ON i.actor = a."user" AND a.side IN ('A', 'B')
        JOIN sides t ON i.target_author = t."user" AND t.side IN ('A', 'B')
        {overlap_joins}
        WHERE i.layer IN ('reply', 'quote') AND i.actor <> i.target_author {overlap_filter}''', inputs)
    if db.execute('''SELECT count(*) FROM frame
        HAVING count(*) <> count(DISTINCT (layer, source_post_id))
               OR count(*) FILTER (WHERE source_post_id IS NULL OR target_post_id IS NULL) > 0''').fetchall():
        raise ValueError("The retained reply/quote interface has invalid or duplicate event IDs")


def _draw_cells(db, topic, *, by_overlap=False):
    suffixes = (":far", ":near") if by_overlap else ("",)
    cells = tuple(base + suffix for base in CELLS for suffix in suffixes)
    within = tuple(base + suffix for base in WITHIN_CELLS for suffix in suffixes)
    populations = dict.fromkeys(cells, 0) | dict(db.execute(
        "SELECT cell, count(*) FROM frame GROUP BY cell").fetchall())
    quotas, draws = {}, {}
    for base in CELLS:
        cap = 20 if base in WITHIN_CELLS else 30
        group = [base + suffix for suffix in suffixes]
        for cell in group:
            quotas[cell] = cap // len(group)
            draws[cell] = min(quotas[cell], populations[cell])
        remaining = cap - sum(draws[cell] for cell in group)
        for cell in group:
            extra = min(remaining, populations[cell] - draws[cell])
            draws[cell] += extra
            remaining -= extra
    remaining = 40 - sum(draws[cell] for cell in within)
    for cell in within:
        extra = min(remaining, populations[cell] - draws[cell])
        draws[cell] += extra
        remaining -= extra
    sample, summary = [], {}
    for cell in cells:
        n, population = draws[cell], populations[cell]
        probability = n / population if population else None
        summary[cell] = {"population": population, "drawn": n, "sampling_fraction": probability,
                         "inclusion_probability": probability, "census": n == population and n > 0,
                         "under_30": cell not in within and 0 < population < 30,
                         "under_initial_quota": 0 < population < quotas[cell]}
        if n:
            rows = query_rows(db, """SELECT * FROM frame WHERE cell = ?
                ORDER BY sha256(concat(?, ':', source_post_id)), source_post_id LIMIT ?""",
                              [cell, seed_for(SEED, topic, cell), n])
            sample.extend(row | {"inclusion_probability": probability} for row in rows)
    return sample, summary


def _add_text(db, sample, chunks):
    wanted = sorted({(row[post], row[user]) for row in sample
                     for post, user in (("source_post_id", "actor"), ("target_post_id", "target_author"))})
    posts, users = map(list, zip(*wanted, strict=True))
    lookup = {(post, user): text for post, user, text in db.execute('''
        WITH wanted AS (SELECT unnest(?::BIGINT[]) AS post_id, unnest(?::BIGINT[]) AS user_id)
        SELECT w.post_id, w.user_id, CASE WHEN count(DISTINCT a.text) = 1 THEN min(a.text) END
        FROM wanted w JOIN read_parquet(?) a USING (post_id, user_id)
        GROUP BY w.post_id, w.user_id''', [posts, users, chunks]).fetchall() if text and text.strip()}
    for row in sample:
        actor = lookup.get((row["source_post_id"], row["actor"]), "")
        target = lookup.get((row["target_post_id"], row["target_author"]), "")
        row.update(actor_text=actor, target_text=target, recovery_status="recovered" if target else "missing",
                   actor_text_status="recovered" if actor else "missing")


def _publish_sample(sheets, keys, sample, manifest, names, share):
    topic = manifest["topic"]
    second, subset = stratified_subset(sample, "cell", share, seed_for(SEED, topic, "double-code"))
    manifest["coder_b_subset"] = subset
    secret = secrets.token_bytes(32)
    sheets.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=keys) as staging:
        staging = Path(staging)
        manifest["coders"] = {}
        manifest["coder_names"] = names
        for coder, indices in zip(CODERS, (list(range(len(sample))), second), strict=True):
            Random(seed_for(SEED, topic, coder, "sheet order")).shuffle(indices)
            sheet_rows, key_rows = [], []
            for i in indices:
                row = sample[i]
                display = "r_" + hmac.new(secret, f"{coder}:{i}".encode(), sha256).hexdigest()
                sheet_rows.append({"display_id": display, "layer": row["layer"],
                                   "recovery_status": row["recovery_status"],
                                   **{field: spreadsheet_text(IDENTIFIER.sub("[redacted]", row[field]))
                                      for field in ("actor_text", "target_text")}})
                key_rows.append({"display_id": display, **{field: row[field] for field in KEY_FIELDS[1:]}})
            write_csv(staging / sheet_name(names[coder], "rq2", topic), SHEET_FIELDS, sheet_rows)
            write_csv(staging / f"{coder}_key.csv", KEY_FIELDS, key_rows)
            manifest["coders"][coder] = {"rows": len(indices),
                                         "keys_sha256": file_sha256(staging / f"{coder}_key.csv")}
        supersede(sheets, [*sheets.glob(f"*__rq2__{topic}__fill_column_*.csv"),
                           *(path for name in LEGACY.values() if (path := sheets / f"{name}.csv").is_file())],
                  batch=staging.name)
        supersede(keys, [*keys.glob("*_key.csv"), *keys.glob("sample.json")], batch=staging.name)
        for coder in CODERS:
            name = sheet_name(names[coder], "rq2", topic)
            (staging / name).replace(sheets / name)
            (staging / f"{coder}_key.csv").replace(keys / f"{coder}_key.csv")
    write_json(keys / "sample.json", manifest)


def generate_sheets(paths, topic, stance, mode, plan_digest, *, source=None, proximity=None, users=None, minimum=None,
                    roster=None, project=PROJECT_ROOT):
    source = source or paths
    names = (load_roster(project) if roster is None else roster)["rq2"]
    explicit_shares = {"all": 1.0, "half": 0.5}
    share = load_coder_b_share(project) if mode is None else explicit_shares[mode]
    allocation = {1.0: "all", 0.5: "half"}.get(share, "partial")
    sheets, keys = directories(paths, topic)
    interactions, pass2_manifest, pass2_digest = retained_source(source, topic)
    design = {"topic": topic, "seed": SEED, "teammate_mode": allocation, "plan_sha256": plan_digest,
              "stance_sha256": file_sha256(stance), "pass2_manifest_sha256": pass2_digest}
    if proximity is not None:
        design.update(overlap_stratified=True, proximity_sha256=file_sha256(proximity))
    manifest_path = keys / "sample.json"
    with run_lock(keys):
        if manifest_path.exists():
            existing = read_json(manifest_path)
            old_share = existing.get("coder_b_subset", {}).get("share", explicit_shares.get(existing.get("teammate_mode")))
            if old_share != share or any(existing.get(key) != value for key, value in design.items()):
                raise ValueError("An RQ2 sample already exists for a different input or allocation")
            if existing.get("coder_names", names) == names:
                for coder in CODERS:
                    _keys(keys, coder, existing)
                    filename = (sheet_name(names[coder], "rq2", topic) if "coder_names" in existing
                                else f"{LEGACY[coder]}.csv")
                    if not (sheets / filename).is_file():
                        raise ValueError("Restore the original blank RQ2 sheet from private storage")
                return existing
            if any(coding_return(paths, topic, role, person, required=False)
                   for role, person in existing["coder_names"].items()):
                check_assignment(existing, names)
        if (any(coding_return(paths, topic, role, person, required=False) for role, person in names.items())
                or any(has_labels(path, VARIABLES) for path in sheets.glob(f"*__rq2__{topic}__fill_column_*.csv"))
                or any((keys / filename).exists() for filename in ("pre_adjudication.json", "adjudication.csv",
                                                                   "evaluation.json"))):
            raise ValueError("Restore the RQ2 sample and keys for the existing labels before proceeding")
        with TemporaryDirectory(dir=keys) as spill, duckdb.connect(config={
            "threads": 4, "memory_limit": "5GB", "temp_directory": spill,
        }) as db:
            _prepare_frame(db, interactions, stance, proximity, users, minimum)
            sample, counts = _draw_cells(db, topic, by_overlap=proximity is not None)
            if not sample:
                raise ValueError(f"No retained reply or quote with two binary side labels for {topic}")
            _add_text(db, sample, authored_chunks(source, pass2_manifest))
        if file_sha256(stance) != design["stance_sha256"]:
            raise ValueError("The stance interface changed while generating RQ2 sheets")
        if proximity is not None and file_sha256(proximity) != design["proximity_sha256"]:
            raise ValueError("The proximity interface changed while generating RQ2 sheets")
        manifest = design | {"cells": counts, "rows": len(sample)}
        _publish_sample(sheets, keys, sample, manifest, names, share)
        return manifest


def _read_csv(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError(f"{path.name} must contain the original columns")
        rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError(f"{path.name} contains a malformed row")
    return rows


def _keys(keys, coder, manifest):
    path = key_path(keys, coder)
    records = manifest["coders"]
    expected = records[coder] if coder in records else records[LEGACY[coder]]
    if file_sha256(path) != expected["keys_sha256"]:
        raise ValueError(f"{path.name} differs from the RQ2 sample manifest")
    rows = _read_csv(path, KEY_FIELDS)
    if len(rows) != expected["rows"]:
        raise ValueError(f"{path.name} has an unexpected row count")
    return rows


def coding_return(paths, topic, coder, person, *, required=True):
    sheets, _ = directories(paths, topic)
    return return_path(paths, person, "rq2", topic, legacy_names(coder), sheets, fields=VARIABLES,
                       required=required, warn=required)


def _completed(path, keys):
    name = path.name
    rows = _read_csv(path, SHEET_FIELDS)
    labels = {row["display_id"]: {field: row[field].strip() for field in VARIABLES} | {"notes": row["notes"]}
              for row in rows}
    if len(rows) != len(labels) or labels.keys() != {row["display_id"] for row in keys}:
        raise ValueError(f"{name} requires exactly one response per display ID")
    if any(label[variable] not in choices for label in labels.values() for variable, choices in VARIABLES.items()):
        raise ValueError(f"{name} requires a valid position, hostility and context_sufficient on every row")
    return labels


def _event(key):
    return key["layer"], key["source_post_id"]


def _adjudication(keys, pairs):
    destination = keys / "adjudication.csv"
    if destination.exists():
        return
    fields = ("coder_A_display_id", "coder_B_display_id", *(f"{coder}_{variable}"
              for coder in (*CODERS, "adjudicated") for variable in VARIABLES), "notes")
    rows = []
    for first, second in pairs:
        if any(first[field] != second[field] for field in VARIABLES):
            rows.append({"coder_A_display_id": first["display_id"], "coder_B_display_id": second["display_id"],
                         **{f"{coder}_{field}": row[field] for coder, row in zip(CODERS, (first, second), strict=True)
                            for field in VARIABLES}})
    with TemporaryDirectory(dir=keys) as scratch:
        staged = Path(scratch) / destination.name
        write_csv(staged, fields, rows)
        staged.replace(destination)


def evaluate(paths, topic, *, roster=None):
    from .rq2_stats import statistics

    names = (load_roster() if roster is None else roster)["rq2"]
    _, keys = directories(paths, topic)
    manifest_path = keys / "sample.json"
    snapshot_path = keys / "pre_adjudication.json"
    report_path = keys / "evaluation.json"
    with run_lock(keys):
        manifest = read_json(manifest_path)
        check_assignment(manifest, names)
        receipt = keys / "evaluation_receipt.json"
        if receipt.is_file():
            check_assignment(read_json(receipt), names)
        digest = file_sha256(manifest_path)
        key_rows = {coder: _keys(keys, coder, manifest) for coder in CODERS}
        if snapshot_path.exists():
            snapshot = read_json(snapshot_path)
            check_assignment(snapshot, names)
            if snapshot["sample_sha256"] != digest:
                raise ValueError("The preserved RQ2 labels belong to a different sample")
        else:
            if (keys / "adjudication.csv").exists() or report_path.exists():
                raise ValueError("Restore the archived RQ2 pre-adjudication labels before evaluating")
            snapshot = {"sample_sha256": digest, "coder_names": names,
                        "labels": {coder: _completed(coding_return(paths, topic, coder, names[coder]), key_rows[coder])
                                   for coder in CODERS}}
            write_json(snapshot_path, snapshot)
        labels = snapshot["labels"]
        by_role = {role: labels[role] if role in labels else labels[LEGACY[role]] for role in CODERS}
        first, second = ({_event(row): row | by_role[role][row["display_id"]] for row in key_rows[role]}
                         for role in CODERS)
        if (len(first) != len(key_rows[CODERS[0]]) or len(second) != len(key_rows[CODERS[1]])
                or not second.keys() <= first.keys()
                or any(second[event]["cell"] != first[event]["cell"] for event in second)):
            raise ValueError("The RQ2 coder keys disagree about membership in the sample")
        pairs = [(first[event], label) for event, label in second.items()]
        report = statistics(manifest, list(first.values()), pairs)
        write_json(report_path, report)
        write_json(receipt, {"stage": "rq2", "topic": topic, "coder_names": names, "sample_sha256": digest,
                             "labels_sha256": file_sha256(snapshot_path)})
        _adjudication(keys, pairs)
        return report


def run_cli(args):
    if args.target == "rq2":
        from .rq2_synthetic import run_synthetic

        run_synthetic(PROJECT_ROOT)
        return
    topics = (args.topic,) if args.topic else TOPICS
    if args.target == "rq2-sheets":
        from .analysis_inputs import require_analysis_inputs
        from .proximity import require_proximity

        plan_digest = frozen_plan(PROJECT_ROOT)
        if args.stance is not None and args.topic is None:
            raise ValueError("--stance requires a single --topic")
    source = load_paths()
    paths = coding_paths(source)
    roster = load_roster()
    if args.target == "rq2-sheets":
        stances = {topic: args.stance or stance_path(paths, topic) for topic in topics}
        if args.topic is None:
            stances = {topic: path for topic, path in stances.items() if path.is_file()}
            if not stances:
                raise ValueError("Missing approved stance labels for all topics")
        for topic, stance in stances.items():
            if not stance.is_file():
                raise ValueError(f"Missing approved stance labels for {topic}: {stance}")
        plan = (PROJECT_ROOT / "analysis_plan.md").read_text(encoding="utf-8-sig")
        for topic in stances:
            require_topic_decision(plan, topic)
        for topic, stance in stances.items():
            inputs = require_analysis_inputs(topic, stance, require_g2=True)
            inputs.stance_rows()  # Validate binary labels against reserved evidence before sampling.
            proximity, _ = require_proximity(source, topic, PROJECT_ROOT, inputs.provenance["pass2_manifest_sha256"])
            manifest = generate_sheets(paths, topic, inputs.stance, args.teammate, plan_digest, source=source,
                                       proximity=proximity, users=inputs.users, minimum=inputs.min_evidence,
                                       roster=roster)
            counts = manifest["coders"]
            print(f"{topic}: " + ", ".join(f"{counts.get(role, counts.get(LEGACY[role]))['rows']} {role} rows"
                                          for role in CODERS))
    else:
        if args.topic is None:
            topics = tuple(topic for topic in topics if (directories(paths, topic)[1] / "sample.json").is_file())
            if not topics:
                raise ValueError("No private RQ2 samples to evaluate")
        for topic in topics:
            report = evaluate(paths, topic, roster=roster)
            publish_evaluation(PROJECT_ROOT, paths, topic, report)
            print(f"{topic}: {report['paired_rows']} paired pre-adjudication rows; "
                  f"{directories(paths, topic)[1] / 'evaluation.json'}")


def publish_evaluation(project, paths, topic, report, *, command=None):
    from .results_manifest import generation_record

    _, keys = directories(paths, topic)
    receipt = read_json(keys / "evaluation_receipt.json")
    manifest = read_json(keys / "sample.json")
    generation = generation_record(
        project, command or f"python -m wtad rq2-eval --topic {topic}",
        config_names=("project.toml", "rq2.toml", "coders.toml"),
        sample_sha256=receipt["sample_sha256"], labels_sha256=receipt["labels_sha256"],
        pass2_manifest_sha256=manifest.get("pass2_manifest_sha256"),
        plan_sha256=manifest.get("plan_sha256"), stance_sha256=manifest.get("stance_sha256"),
        proximity_sha256=manifest.get("proximity_sha256"),
    )
    result = report | {"synthetic": False, "generation": generation}
    write_json(project / "results" / f"rq2_evaluation_{topic}.json", result)
    return result
