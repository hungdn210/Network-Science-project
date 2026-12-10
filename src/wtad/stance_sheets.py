"""Sample the pass-2 stance frame and publish private blind sheets and keys."""

from collections import defaultdict
import csv
from dataclasses import dataclass
from hashlib import sha256
import hmac
from itertools import groupby
import json
from pathlib import Path
from random import Random
import re
import secrets
from tempfile import TemporaryDirectory
import tomllib

import duckdb

from .analysis_inputs import retained_interface_paths
from .coding_roster import (CODERS, LEGACY, assignments, check_assignment, has_labels, key_path, legacy_names, private_path,
                            return_path, sheet_name, supersede)
from .coding_subset import stratified_subset, valid_share
from .config import PROJECT_ROOT
from .pass1_state import file_sha256, read_json, write_json
from .pass2_sheets import spreadsheet_text, write_csv
from .pass2_text import TOPICS
from .stance_eval import LABELS
from .stance_model import POST_SEPARATOR

SHEET_FIELDS = ("display_id", "text", "label")


@dataclass(frozen=True)
class Settings:
    seed: int
    pilot_size: int
    development_size: int
    heldout_size: int
    evidence_cap: int
    unclear_half_width: float
    outer_folds: int
    calibration_folds: int
    bootstrap_draws: int
    heldout_coder_b_share: float = 0.5

    @classmethod
    def load(cls, project=PROJECT_ROOT):
        with (project / "config/stance.toml").open("rb") as stream:
            settings = cls(**tomllib.load(stream))
        if (min(settings.pilot_size, settings.development_size, settings.heldout_size) < 9
                or settings.evidence_cap < 1 or not 0 < settings.unclear_half_width < 0.5
                or min(settings.outer_folds, settings.calibration_folds) < 2 or settings.bootstrap_draws < 1
                or not valid_share(settings.heldout_coder_b_share)):
            raise ValueError("Invalid stance settings")
        return settings


@dataclass(frozen=True)
class User:
    user: int
    activity: int
    count: int


def seed_for(seed, *parts):
    return int.from_bytes(sha256(":".join(map(str, (seed, *parts))).encode()).digest()[:8], "big")


def authored_text_manifest(paths):
    return paths.derived / "pass1/pass1_manifest.json"


def authored_text_chunks(manifest_path, manifest):
    entries = sorted(manifest["member_ranges"].values(), key=lambda item: item["member_range"][0])
    for entry in entries:
        info = entry["files"]["authored_text"]
        name = info["name"]
        if Path(name).name != name or not name.endswith(".parquet"):
            raise ValueError("Invalid authored-text chunk name")
        yield manifest_path.parent / "authored_text" / name, info["bytes"]


class EvidenceSource:
    """Join only the reserved topic/user/post IDs to the linked authored-text chunks."""

    def __init__(self, paths, topic, db):
        self.db = db
        manifest_path, _, users_path = retained_interface_paths(paths, topic)
        if not manifest_path.is_file():
            raise ValueError(f"Missing pass-2 manifest: {manifest_path}")
        manifest = read_json(manifest_path)
        self.manifest_digest = file_sha256(manifest_path)
        self.threshold = manifest.get("primary_k")
        if (topic not in TOPICS or manifest.get("scope") != "full" or manifest.get("source_directory") != "pass1"
                or type(self.threshold) is not int or self.threshold < 1):
            raise ValueError("Stance sheets require the complete full-archive pass-2 manifest")
        sizes = manifest["private_output_bytes"]["interfaces"]
        if users_path.name not in sizes or users_path.stat().st_size != sizes[users_path.name]:
            raise ValueError("The pass-2 users interface differs from its manifest")
        with users_path.open("rb"):
            pass  # Surface access-denied errors before DuckDB expands the Parquet path.

        pass1_path = authored_text_manifest(paths)
        pass1_manifest = read_json(pass1_path)
        reuse_key = manifest.get("pass1_reuse_key")
        if not reuse_key or pass1_manifest.get("reuse_key") != reuse_key or pass1_manifest.get("scope") != "full":
            raise ValueError("The authored text must come from the full pass-1 run linked by pass 2")
        self.chunks = []
        for chunk, size in authored_text_chunks(pass1_path, pass1_manifest):
            if chunk.stat().st_size != size:
                raise ValueError("An authored-text chunk differs from its manifest")
            self.chunks.append(str(chunk))
        if not self.chunks:
            raise ValueError("No completed authored-text chunks")

        db.execute("""CREATE TEMP TABLE stance_users AS
            SELECT "user", authored_topical_posts AS activity, evidence_posts AS n, evidence_post_ids AS ids
            FROM read_parquet(?)""", [str(users_path)])
        invalid = db.execute("""
            SELECT count(*) FILTER (WHERE "user" IS NULL OR activity IS NULL OR activity < 0
                       OR n IS NULL OR ids IS NULL OR n <> len(ids) OR n <> list_unique(ids)),
                   count(*) - count(DISTINCT "user") FROM stance_users
        """).fetchone()
        if any(invalid):
            raise ValueError("Invalid users or evidence IDs in the pass-2 interface")

    def users(self):
        return [User(*row) for row in self.db.execute(
            'SELECT "user", activity, n FROM stance_users ORDER BY "user"').fetchall()]

    def posts(self, users=None, *, cap=None):
        """Yield grouped capped evidence, in ascending post ID order."""
        ids = None if users is None else [user.user for user in users]
        result = self.db.execute("""
            WITH wanted AS (
                SELECT "user", unnest(list_slice(list_sort(ids), 1, coalesce(?::BIGINT, n))) AS post_id
                FROM stance_users WHERE (?::BIGINT[] IS NULL AND n > 0)
                                      OR "user" IN (SELECT unnest(?::BIGINT[]))
            )
            SELECT w."user", w.post_id,
                   CASE WHEN count(DISTINCT a.text) = 1 THEN first(a.text ORDER BY a.member_ordinal, a.row_in_member)
                        ELSE error('Missing or conflicting text for a reserved evidence ID') END AS text
            FROM wanted w
            LEFT JOIN read_parquet(?) a ON a.user_id = w."user" AND a.post_id = w.post_id
                                        AND a.lang_eng AND a.in_window AND trim(a.text) <> ''
            GROUP BY w."user", w.post_id ORDER BY w."user", w.post_id
        """, [cap, ids, ids, self.chunks])

        def rows():
            while batch := result.fetchmany(4096):
                yield from batch

        for user, posts in groupby(rows(), key=lambda row: row[0]):
            yield user, [(post, text) for _, post, text in posts]

    def distinct_posts(self, users):
        """Yield each account's distinct raw texts with their earliest reserved post IDs."""
        for user, posts in self.posts(users):
            first_ids = {}
            for post, text in posts:
                first_ids.setdefault(text, post)
            yield user, [(post, text) for text, post in first_ids.items()]

    def capped_distinct_posts(self, users, cap, *, counts=None):
        """Yield prediction and validation evidence, optionally recording pre-cap counts."""
        for user, posts in self.distinct_posts(users):
            if counts is not None:
                counts.append(len(posts))
            yield user, posts[:cap]


def _draw(strata, size, seed, *, pilot=False):
    """Allocate by cycling through strata, then take SRS without replacement within each."""
    rng = Random(seed)
    order = sorted(strata)
    rng.shuffle(order)
    if pilot:
        order = [key for key in order if key != "other"] * 2 + [key for key in order if key == "other"]
    sizes = dict.fromkeys(strata, 0)
    while sum(sizes.values()) < size:
        before = sum(sizes.values())
        for key in order:
            if sizes[key] < len(strata[key]) and sum(sizes.values()) < size:
                sizes[key] += 1
        if sum(sizes.values()) == before:
            break
    sample = {}
    for stratum, members in sorted(strata.items()):
        for item in rng.sample(members, sizes[stratum]):
            sample[item] = {"stratum": stratum, "inclusion_probability": sizes[stratum] / len(members)}
    summary = {key: {"population": len(members), "drawn": sizes[key]} for key, members in sorted(strata.items())}
    return sample, summary


def _activity(users, seed):
    ordered = sorted(users, key=lambda row: (row.activity, seed_for(seed, row.user), row.user))
    return {row.user: f"activity_{1 + (3 * index // len(ordered))}" for index, row in enumerate(ordered)}


def _cap_report(users, cap, *, distinct_counts=None):
    counts = [user.count for user in users] if distinct_counts is None else distinct_counts
    available = sum(user.count for user in users)
    shown = sum(min(count, cap) for count in counts)
    report = {"users": len(users), "users_capped": sum(count > cap for count in counts),
              "posts_available": available, "posts_shown": shown, "posts_omitted": available - shown}
    if distinct_counts is not None:
        report["duplicate_posts_omitted"] = available - sum(distinct_counts)
    return report


def pilot_sample(source, topic, settings, project):
    with (project / "config/propositions_v0.toml").open("rb") as stream:
        config = tomllib.load(stream)[topic]
    a, b = (re.compile(config[f"pilot_{side}"], re.IGNORECASE) for side in ("a", "b"))
    strata = defaultdict(list)
    for user, posts in source.posts():
        for post, text in posts:
            cue = "cue_B" if b.search(text) else "cue_A" if a.search(text) else "other"
            strata[cue].append((user, post))
    selected, summary = _draw(strata, settings.pilot_size, seed_for(settings.seed, topic, "pilot"), pilot=True)
    users = [User(user, 0, 0) for user in sorted({user for user, _ in selected})]
    rows = [{"user": user, "text": text, "evidence_ids": [post], **selected[user, post]}
            for user, posts in source.posts(users) for post, text in posts if (user, post) in selected]
    return rows, {"strata": summary}


def user_sample(source, topic, stage, settings, users, predictions=None):
    strata = defaultdict(list)
    seed = seed_for(settings.seed, topic, stage)
    lower, upper = 0.5 - settings.unclear_half_width, 0.5 + settings.unclear_half_width
    for user, activity in _activity(users, seed).items():
        stratum = activity
        if predictions is not None:
            prediction = predictions[user]
            band = "unclear" if lower <= prediction["probability_a"] <= upper else "outside"
            stratum = f"{band}:{prediction['side']}:{activity}"
        strata[stratum].append(user)
    size = settings.development_size if stage == "dev" else settings.heldout_size
    selected, summary = _draw(strata, size, seed)
    sampled_users = [user for user in users if user.user in selected]
    fields = ("probability_a", "side") if predictions is not None else ()
    cap = settings.evidence_cap
    heldout = stage == "heldout"
    counts = []
    evidence = (source.capped_distinct_posts(sampled_users, cap, counts=counts) if heldout
                else source.posts(sampled_users, cap=cap))
    rows = [{"user": user, "text": POST_SEPARATOR.join(text for _, text in posts),
             "evidence_ids": [post for post, _ in posts], **selected[user],
             **{name: predictions[user][name] for name in fields}} for user, posts in evidence]
    frame_report = _cap_report(users, cap)
    if heldout:
        frame_report["basis"] = "reserved_post_ids_before_deduplication"
    return rows, {"strata": summary, "evidence_threshold": source.threshold, "evidence_cap": cap,
                  "cap_in_frame": frame_report,
                  "cap_in_sample": _cap_report(sampled_users, cap, distinct_counts=counts if heldout else None)}


def split_development(rows, size, seed):
    """Draw a simple random subset of the already sampled development users."""
    selected = set(Random(seed).sample(sorted(row["user"] for row in rows), min(size, len(rows))))
    return ([row for row in rows if row["user"] not in selected],
            [row for row in rows if row["user"] in selected])


def directories(paths, stage, topic):
    sheets, keys = (paths.derived / name / stage / topic for name in ("stance_sheets", "stance_keys"))
    if any(path.resolve().is_relative_to(PROJECT_ROOT) for path in (sheets, keys)):
        raise ValueError("Stance sheets and keys require private storage outside the repository")
    return sheets, keys


def existing_templates(sheets, stage, topic):
    return [*sheets.glob(f"*__{stage}__{topic}__fill_column_label.csv"),
            *(path for name in LEGACY.values() if (path := sheets / f"{name}.csv").is_file())]


def ready_sample(paths, stage, topic, names, source_digest):
    sheets, keys = directories(paths, stage, topic)
    manifest = keys / "sample.json"
    sample = read_json(manifest) if manifest.is_file() else {}
    return (sample.get("coder_names") == names and sample.get("pass2_manifest_sha256") == source_digest
            and all((sheets / sheet_name(person, stage, topic)).is_file()
                    and (keys / f"{role}_key.csv").is_file() for role, person in names.items()))


def check_reissue(paths, stage, topic, names):
    sheets, keys = directories(paths, stage, topic)
    manifest = keys / "sample.json"
    old_names = read_json(manifest).get("coder_names", {}) if manifest.is_file() else {}
    # Protect returns under the former assignment as well as the current one.
    returned = any(return_path(paths, person, stage, topic, legacy_names(role), sheets,
                               required=False, warn=False)
                   for registry in (old_names, names) for role, person in registry.items())
    if (returned or any(sheets.glob("*.completed.csv")) or (keys / "pre_adjudication.csv").exists()
            or any(has_labels(path, ("label",)) for path in existing_templates(sheets, stage, topic))):
        raise ValueError(f"Preserve the original returns and keys before reissuing {stage} {topic}")


def publish_sample(paths, topic, stage, source_digest, rows, summary, names, seed, *, coder_b_share=None,
                   minority_sides=None):
    sheets, keys = directories(paths, stage, topic)
    if not rows and not (stage == "dev" and "reliability_sample_sha256" in summary):
        raise ValueError(f"No eligible rows for {stage} {topic}")
    orders = {coder: list(range(len(rows))) for coder in names}
    if coder_b_share is not None:
        priority = None if minority_sides is None else {row["stratum"] for row in rows if row["side"] in minority_sides}
        selected, subset = stratified_subset(rows, "stratum", coder_b_share,
                                             seed_for(seed, topic, stage, "coder_B subset"), priority_strata=priority)
        if minority_sides is not None:
            subset["predicted_minority_sides"] = minority_sides
        orders[CODERS[1]] = selected
        summary = summary | {"coder_b_subset": subset}
    with TemporaryDirectory(dir=keys) as scratch:
        scratch = Path(scratch)
        sheets.mkdir(parents=True, exist_ok=True)
        secret = secrets.token_bytes(32)
        key_fields = ("display_id", "user", "evidence_ids", "stratum", "inclusion_probability")
        if stage == "heldout":
            key_fields += ("probability_a", "side")
        for coder, person in names.items():
            order = orders[coder]
            Random(seed_for(seed, topic, stage, coder)).shuffle(order)
            sheet_rows, key_rows = [], []
            for i in order:
                row = rows[i]
                display_id = "s_" + hmac.new(secret, f"{coder}:{i}".encode(), sha256).hexdigest()
                sheet_rows.append({"display_id": display_id, "text": spreadsheet_text(row["text"]), "label": ""})
                key_rows.append({"display_id": display_id, **{field: row[field] for field in key_fields[1:]}}
                                | {"evidence_ids": json.dumps(row["evidence_ids"])})
            write_csv(scratch / sheet_name(person, stage, topic), SHEET_FIELDS, sheet_rows)
            write_csv(scratch / f"{coder}_key.csv", key_fields, key_rows)
        if coder_b_share is not None:
            summary["keys_sha256"] = {coder: file_sha256(scratch / f"{coder}_key.csv") for coder in names}
        write_json(scratch / "sample.json", {"stage": stage, "topic": topic, "pass2_manifest_sha256": source_digest,
                                            "rows": len(rows), "coder_names": names, **summary})
        supersede(sheets, existing_templates(sheets, stage, topic), batch=scratch.name)
        supersede(keys, [*keys.glob("*_key.csv"), *keys.glob("sample.json")], batch=scratch.name)
        for coder, person in names.items():
            name = sheet_name(person, stage, topic)
            (scratch / name).replace(private_path(sheets / name))
            (scratch / f"{coder}_key.csv").replace(keys / f"{coder}_key.csv")
        (scratch / "sample.json").replace(keys / "sample.json")


def sample_keys(paths, stage, topic, coder, source_digest=None):
    _, keys = directories(paths, stage, topic)
    manifest = read_json(keys / "sample.json")
    if source_digest is not None and manifest["pass2_manifest_sha256"] != source_digest:
        raise ValueError("Stance sheet keys belong to a different pass-2 run")
    path = key_path(keys, coder)
    if "keys_sha256" in manifest and file_sha256(path) != manifest["keys_sha256"][coder]:
        raise ValueError("Stance key differs from the sample manifest")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    expected = manifest["rows"]
    if coder == CODERS[1] and (subset := manifest.get("coder_b_subset")) is not None:
        expected = sum(stratum["drawn"] for stratum in subset["strata"].values())
    if len(rows) != expected or len({row["display_id"] for row in rows}) != len(rows):
        raise ValueError("Stance key row count or display IDs differ from the sample manifest")
    return rows


def completed_labels(paths, stage, topic, coder, keys, roster):
    sheets, directory = directories(paths, stage, topic)
    names = assignments(stage, roster)
    check_assignment(read_json(directory / "sample.json"), names)
    path = return_path(paths, names[coder], stage, topic, legacy_names(coder), sheets)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != SHEET_FIELDS:
            raise ValueError(f"{path.name} must contain the original sheet columns")
        rows = list(reader)
    labels = {row["display_id"]: (row["label"] or "").strip() for row in rows}
    if (len(rows) != len(labels) or set(labels) != {row["display_id"] for row in keys}
            or not set(labels.values()) <= set(LABELS)):
        raise ValueError(f"{path.name} requires exactly one valid label for every display ID")
    return labels
