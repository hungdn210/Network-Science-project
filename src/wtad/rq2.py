"""Sample retained interaction events and manage private blind RQ2 coding."""

import csv
from hashlib import sha256
import hmac
from pathlib import Path
from random import Random
import re
import secrets
from tempfile import TemporaryDirectory

import duckdb

from .analysis_freeze import has_frozen_marker, require_topic_decision
from .config import PROJECT_ROOT, load_paths
from .pass1_state import file_sha256, read_json, run_lock, write_json
from .pass2_sheets import query_rows, spreadsheet_text, write_csv
from .pass2_text import TOPICS
from .private_paths import coding_paths
from .stance_eval import CODERS, LABELS as STANCE_LABELS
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


def _prepare_frame(db, interactions, stance):
    db.execute('''CREATE TEMP TABLE sides AS
        SELECT "user", side, confidence, evidence_ids FROM read_parquet(?)''', [str(stance)])
    total, unique, invalid, binary = db.execute('''
        SELECT count(*), count(DISTINCT "user"),
               count(*) FILTER (WHERE side IS NULL OR side NOT IN (SELECT unnest(?))),
               count(*) FILTER (WHERE side IN ('A', 'B')) FROM sides
    ''', [list(STANCE_LABELS)]).fetchall()[0]
    if total != unique or invalid or not binary:
        raise ValueError("RQ2 needs a valid stance interface with unique users and at least one A/B label")
    # The pass-2 export is already filtered on evidence IDs and exact-copy hashes across topics.
    db.execute('''CREATE TEMP TABLE frame AS
        SELECT i.layer, i.source_post_id, i.target_post_id, i.actor, i.target_author,
               concat(i.layer, ':', CASE WHEN a.side = t.side THEN 'within'
                           ELSE concat(a.side, '→', t.side) END) AS cell
        FROM read_parquet(?) i JOIN sides a ON i.actor = a."user" AND a.side IN ('A', 'B')
        JOIN sides t ON i.target_author = t."user" AND t.side IN ('A', 'B')
        WHERE i.layer IN ('reply', 'quote')''', [str(interactions)])
    if db.execute('''SELECT count(*) FROM frame
        HAVING count(*) <> count(DISTINCT (layer, source_post_id))
               OR count(*) FILTER (WHERE source_post_id IS NULL OR target_post_id IS NULL) > 0''').fetchall():
        raise ValueError("The retained reply/quote interface has invalid or duplicate event IDs")


def _draw_cells(db, topic):
    populations = dict.fromkeys(CELLS, 0) | dict(db.execute(
        "SELECT cell, count(*) FROM frame GROUP BY cell").fetchall())
    draws = {cell: min(30, populations[cell]) for cell in CROSS_CELLS}
    draws.update({cell: min(20, populations[cell]) for cell in WITHIN_CELLS})
    remaining = 40 - sum(draws[cell] for cell in WITHIN_CELLS)
    for cell in WITHIN_CELLS:
        extra = min(remaining, populations[cell] - draws[cell])
        draws[cell] += extra
        remaining -= extra
    sample, summary = [], {}
    for cell in CELLS:
        n, population = draws[cell], populations[cell]
        probability = n / population if population else None
        summary[cell] = {"population": population, "drawn": n, "sampling_fraction": probability,
                         "inclusion_probability": probability, "census": n == population and n > 0,
                         "under_30": cell in CROSS_CELLS and 0 < population < 30,
                         "under_initial_quota": 0 < population < (30 if cell in CROSS_CELLS else 20)}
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


def _publish_sample(sheets, keys, sample, manifest):
    topic, mode = manifest["topic"], manifest["teammate_mode"]
    teammate_size = len(sample) if mode == "all" else (len(sample) + 1) // 2
    teammate_rows = Random(seed_for(SEED, topic, "double-code")).sample(range(len(sample)), teammate_size)
    secret = secrets.token_bytes(32)
    sheets.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=keys) as staging:
        staging = Path(staging)
        manifest["coders"] = {}
        for coder, indices in zip(CODERS, (list(range(len(sample))), sorted(teammate_rows)), strict=True):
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
            write_csv(staging / f"{coder}.csv", SHEET_FIELDS, sheet_rows)
            write_csv(staging / f"{coder}_key.csv", KEY_FIELDS, key_rows)
            manifest["coders"][coder] = {"rows": len(indices),
                                         "keys_sha256": file_sha256(staging / f"{coder}_key.csv")}
        for coder in CODERS:
            (staging / f"{coder}.csv").replace(sheets / f"{coder}.csv")
            (staging / f"{coder}_key.csv").replace(keys / f"{coder}_key.csv")
    write_json(keys / "sample.json", manifest)


def generate_sheets(paths, topic, stance, mode, plan_digest, *, source=None):
    source = source or paths
    sheets, keys = directories(paths, topic)
    interactions, pass2_manifest, pass2_digest = retained_source(source, topic)
    design = {"topic": topic, "seed": SEED, "teammate_mode": mode, "plan_sha256": plan_digest,
              "stance_sha256": file_sha256(stance), "pass2_manifest_sha256": pass2_digest}
    manifest_path = keys / "sample.json"
    with run_lock(keys):
        if manifest_path.exists():
            existing = read_json(manifest_path)
            if any(existing.get(key) != value for key, value in design.items()):
                raise ValueError("An RQ2 sample already exists for a different input or allocation")
            for coder in CODERS:
                _keys(keys, coder, existing)
                if not (sheets / f"{coder}.csv").is_file():
                    raise ValueError("Restore the original blank RQ2 sheet from private storage")
            return existing
        if (any((sheets / f"{coder}.completed.csv").exists() for coder in CODERS)
                or any((keys / filename).exists() for filename in ("pre_adjudication.json", "adjudication.csv",
                                                                   "evaluation.json"))):
            raise ValueError("Restore the RQ2 sample and keys for the existing labels before proceeding")
        with TemporaryDirectory(dir=keys) as spill, duckdb.connect(config={
            "threads": 4, "memory_limit": "5GB", "temp_directory": spill,
        }) as db:
            _prepare_frame(db, interactions, stance)
            sample, counts = _draw_cells(db, topic)
            if not sample:
                raise ValueError(f"No retained reply or quote with two binary side labels for {topic}")
            _add_text(db, sample, authored_chunks(source, pass2_manifest))
        if file_sha256(stance) != design["stance_sha256"]:
            raise ValueError("The stance interface changed while generating RQ2 sheets")
        manifest = design | {"cells": counts, "rows": len(sample)}
        _publish_sample(sheets, keys, sample, manifest)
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
    path = keys / f"{coder}_key.csv"
    expected = manifest["coders"][coder]
    if file_sha256(path) != expected["keys_sha256"]:
        raise ValueError(f"{path.name} differs from the RQ2 sample manifest")
    rows = _read_csv(path, KEY_FIELDS)
    if len(rows) != expected["rows"]:
        raise ValueError(f"{path.name} has an unexpected row count")
    return rows


def _completed(sheets, coder, keys):
    name = f"{coder}.completed.csv"
    rows = _read_csv(sheets / name, SHEET_FIELDS)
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
    fields = ("harry_display_id", "teammate_display_id", *(f"{coder}_{variable}"
              for coder in (*CODERS, "adjudicated") for variable in VARIABLES), "notes")
    rows = []
    for harry, teammate in pairs:
        if any(harry[field] != teammate[field] for field in VARIABLES):
            rows.append({"harry_display_id": harry["display_id"], "teammate_display_id": teammate["display_id"],
                         **{f"{coder}_{field}": row[field] for coder, row in zip(CODERS, (harry, teammate), strict=True)
                            for field in VARIABLES}})
    with TemporaryDirectory(dir=keys) as scratch:
        staged = Path(scratch) / destination.name
        write_csv(staged, fields, rows)
        staged.replace(destination)


def evaluate(paths, topic):
    from .rq2_stats import statistics

    sheets, keys = directories(paths, topic)
    manifest_path = keys / "sample.json"
    manifest = read_json(manifest_path)
    digest = file_sha256(manifest_path)
    snapshot_path = keys / "pre_adjudication.json"
    report_path = keys / "evaluation.json"
    with run_lock(keys):
        key_rows = {coder: _keys(keys, coder, manifest) for coder in CODERS}
        if snapshot_path.exists():
            snapshot = read_json(snapshot_path)
            if snapshot["sample_sha256"] != digest:
                raise ValueError("The preserved RQ2 labels belong to a different sample")
        else:
            if (keys / "adjudication.csv").exists() or report_path.exists():
                raise ValueError("Restore the archived RQ2 pre-adjudication labels before evaluating")
            snapshot = {"sample_sha256": digest,
                        "labels": {coder: _completed(sheets, coder, key_rows[coder]) for coder in CODERS}}
            write_json(snapshot_path, snapshot)
        first, second = ({_event(row): row | snapshot["labels"][coder][row["display_id"]] for row in key_rows[coder]}
                         for coder in CODERS)
        pairs = [(first[event], label) for event, label in second.items()]
        report = statistics(manifest, list(first.values()), pairs)
        write_json(report_path, report)
        _adjudication(keys, pairs)
        return report


def run_cli(args):
    if args.target == "rq2":
        from .rq2_synthetic import run_synthetic

        run_synthetic(PROJECT_ROOT)
        return
    topics = (args.topic,) if args.topic else TOPICS
    if args.target == "rq2-sheets":
        plan_digest = frozen_plan(PROJECT_ROOT)
        if args.stance is not None and args.topic is None:
            raise ValueError("--stance requires a single --topic")
    source = load_paths()
    paths = coding_paths(source)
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
            manifest = generate_sheets(paths, topic, stance, args.teammate, plan_digest, source=source)
            counts = manifest["coders"]
            print(f"{topic}: {counts['harry']['rows']} Harry rows, {counts['teammate']['rows']} teammate rows")
    else:
        if args.topic is None:
            topics = tuple(topic for topic in topics if (directories(paths, topic)[1] / "sample.json").is_file())
            if not topics:
                raise ValueError("No private RQ2 samples to evaluate")
        for topic in topics:
            report = evaluate(paths, topic)
            print(f"{topic}: {report['paired_rows']} paired pre-adjudication rows; "
                  f"{directories(paths, topic)[1] / 'evaluation.json'}")
