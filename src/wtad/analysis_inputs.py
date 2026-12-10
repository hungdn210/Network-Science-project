"""Read the frozen study's private retained interactions and evidence labels."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from .analysis_freeze import has_frozen_marker, require_topic_decision
from .config import PROJECT_ROOT, load_paths
from .pass1_state import file_sha256
from .pass2_text import TOPICS
from .private_paths import coding_paths
from .rq1 import EXCLUDED_SIDES, SIDES

ANALYSIS_CONFIGS = ("project.toml", "pass2.toml", "dictionaries_v0.toml",
                    "stance.toml", "stance_thresholds.toml", "propositions_v0.toml")
DEFAULT_METHOD = "tfidf_logreg"


def parquet_rows(path, columns):
    from pyarrow.parquet import ParquetFile

    for batch in ParquetFile(path).iter_batches(columns=columns):
        yield from batch.to_pylist()


@dataclass(frozen=True)
class AnalysisInputs:
    topic: str
    interactions: Path
    users: Path
    stance: Path
    min_evidence: int
    provenance: dict

    def stance_rows(self, *, require_binary=True):
        evidence = {
            row["user"]: set(row["evidence_post_ids"])
            for row in parquet_rows(self.users, ("user", "evidence_post_ids"))
        }
        rows = []
        seen = set()
        for row in parquet_rows(self.stance, ("user", "side", "evidence_ids")):
            user, side, ids = row["user"], row["side"], row["evidence_ids"]
            if user is None or user in seen or side not in (*SIDES, *EXCLUDED_SIDES[:-1]):
                raise ValueError("Stance interface requires unique user IDs and valid stance labels.")
            seen.add(user)
            reserved = evidence.get(user, set())
            if side in SIDES:
                if not ids or not set(ids) <= reserved:
                    raise ValueError("Binary stance labels must cite reserved evidence posts for their user.")
                if len(reserved) < self.min_evidence:
                    row["side"] = "insufficient"
            rows.append(row)
        if require_binary and not any(row["side"] in SIDES for row in rows):
            raise ValueError("Stance interface contains no A/B label meeting the primary evidence threshold.")
        return rows

    def interaction_rows(self, *, clock=False):
        columns = ("actor", "target_author", "layer", "target_post_id")
        if clock:
            columns += ("time", "time_kind")
        return parquet_rows(self.interactions, columns)


def require_analysis_inputs(topic=None, stance=None, *, project=PROJECT_ROOT, require_g2=False):
    plan = project / "analysis_plan.md"
    contents = plan.read_bytes() if plan.is_file() else b""
    missing = []
    plan_text = contents.decode("utf-8-sig")
    frozen = has_frozen_marker(plan_text)
    if not frozen:
        missing.append("Missing input: an affirmative FROZEN marker in analysis_plan.md.")
    if frozen and require_g2:
        topic = require_topic_decision(plan_text, topic)
    try:
        paths = load_paths(project)
    except ValueError as error:
        paths = None
        missing.append(f"Missing input: data root. {error}")

    if stance is not None:
        stance = project / stance
        if topic is None:
            topic = next((name for name in TOPICS if stance.name.startswith(f"stance_{name}_")), None)
            if topic is None:
                missing.append("Missing input: --topic for the supplied --stance file.")
        if not stance.is_file():
            missing.append(f"Missing input: stance labels at {stance}.")
    else:
        root = coding_paths(paths).derived if paths else Path("derived")
        candidates = [
            root / "stance_keys" / "model" / name / f"stance_{name}_{DEFAULT_METHOD}.parquet"
            for name in ((topic,) if topic else TOPICS)
        ]
        available = [file for file in candidates if paths and file.is_file()]
        if len(available) == 1:
            stance = available[0]
            topic = topic or stance.parent.name
        elif available:
            missing.append("Missing input: --topic selecting the frozen primary topic (multiple stance files exist).")
        else:
            for file in candidates:
                missing.append(f"Missing input: stance labels at {file}.")
    if missing:
        raise RuntimeError("\n".join(missing))

    interactions, users, threshold, manifest_digest, reuse_key = require_retained_interfaces(paths, topic, project=project)
    return AnalysisInputs(topic, interactions, users, stance, threshold, {
        "plan_sha256": sha256(contents).hexdigest(),
        "stance_sha256": file_sha256(stance),
        "pass1_reuse_key": reuse_key,
        "pass2_manifest_sha256": manifest_digest,
    })


def retained_interface_paths(paths, topic):
    directory = paths.derived / "pass2"
    return (directory / "pass2_manifest.json", directory / f"interactions_{topic}.parquet",
            directory / f"users_{topic}.parquet")


def require_retained_interfaces(paths, topic, *, project=PROJECT_ROOT, pre_label=False):
    manifest_path, interactions, users = retained_interface_paths(paths, topic)
    missing_files = [f"Missing input: {path}." for path in (manifest_path, interactions, users) if not path.is_file()]
    if missing_files:
        raise RuntimeError("\n".join(missing_files))
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    if manifest.get("scope") != "full" or manifest.get("source_directory") != "pass1":
        raise ValueError("The retained interactions require a full-archive pass-2 manifest.")
    sizes = manifest["private_output_bytes"]["interfaces"]
    if pre_label:
        allowed = {path.name for name in TOPICS for path in retained_interface_paths(paths, name)[1:]}
        if not isinstance(sizes, dict) or sizes.keys() - allowed or manifest.get("anchor_dictionary") != "strict":
            raise ValueError("Expected only the strict-topic Pass 2 interfaces in the manifest.")
    for path in (interactions, users):
        if sizes.get(path.name) != path.stat().st_size:
            raise ValueError(f"{path.name} differs from the pass-2 manifest.")
    with (project / "config/pass2.toml").open("rb") as stream:
        threshold = tomllib.load(stream)["primary_threshold"]
    if manifest.get("primary_k") != threshold or not manifest.get("pass1_reuse_key"):
        raise ValueError("The pass-2 manifest needs the primary evidence threshold and pass-1 reuse key.")
    return interactions, users, threshold, sha256(manifest_bytes).hexdigest(), manifest["pass1_reuse_key"]
