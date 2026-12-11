"""Extract private comparison posts and distinct reactions from Pass 1."""

from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib

import duckdb

from .analysis_inputs import require_retained_interfaces
from .config import PROJECT_ROOT
from .pass1 import load_pass1_manifest
from .pass1_state import read_json, run_lock, write_json
from .pass2 import manifest_files
from .pass2_text import TOPICS

SEED = 20261214
TABLES = ("actions", "authored_text", "authored_text_candidates")
OUTPUTS = ("posts", "reactions")


def comparison_directory(paths, project):
    directory = (paths.derived / "comparison").resolve()
    if directory.is_relative_to(project.resolve()):
        raise ValueError("Comparison posts require private storage outside the repository.")
    return directory


def extract_file_hash(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _retained(db, interactions):
    first, second = map(str, interactions)
    db.execute("""
        CREATE TEMP TABLE retained AS
        SELECT target_post_id AS post_id, target_author AS author, actor, layer, 1 AS topic
        FROM read_parquet(?) WHERE actor <> target_author
        UNION ALL
        SELECT target_post_id, target_author, actor, layer, 2
        FROM read_parquet(?) WHERE actor <> target_author
    """, [first, second])
    db.execute("""
        CREATE TEMP TABLE cohorts AS
        WITH participants AS (
            SELECT topic, layer, unnest([actor, author]) AS account FROM retained
        ), common AS (
            SELECT topic, account FROM participants GROUP BY topic, account
            HAVING count(DISTINCT layer) = 3
        )
        SELECT account, bit_or(topic) AS topics FROM common GROUP BY account;

        CREATE TEMP TABLE topic_posts AS
        SELECT post_id, author, bool_or(topic = 1) AS topic_israel_palestine,
               bool_or(topic = 2) AS topic_russia_ukraine
        FROM retained GROUP BY post_id, author;
        DROP TABLE retained;
    """)


def _reaction_keys(db, actions, candidates):
    db.execute("""
        CREATE TEMP TABLE candidates AS
        SELECT DISTINCT post_id FROM read_parquet(?) WHERE post_id >= 0
    """, [candidates])
    db.execute("""
        CREATE TEMP TABLE action_keys AS
        WITH potential AS (
            SELECT source_post_id, target_post_id, target_author, actor, layer,
                   actor >= 0 AND target_author >= 0 AND actor <> target_author
                       AND NOT coalesce(list_contains(flags, 'self_edge'), false) AS valid_reaction,
                   source_post_id >= 0 AND layer IN ('reply', 'quote') AS may_block
            FROM read_parquet(?)
            WHERE target_post_id >= 0 AND layer IN ('reply', 'quote', 'repost')
        ), marked AS (
            SELECT a.source_post_id, a.target_post_id AS post_id, a.target_author AS author, a.actor, a.layer,
                   c.post_id IS NOT NULL AND a.may_block AS blocks_source,
                   c.post_id IS NULL AND a.valid_reaction
                       AND (sampled(a.target_post_id) OR (ac.topics & au.topics) <> 0) AS keep_reaction
            FROM (SELECT * FROM potential WHERE valid_reaction OR may_block) a
            LEFT JOIN candidates c ON a.target_post_id = c.post_id
            LEFT JOIN cohorts ac ON a.actor = ac.account
            LEFT JOIN cohorts au ON a.target_author = au.account
        )
        SELECT * FROM marked WHERE blocks_source OR keep_reaction
    """, [actions])
    db.execute("""
        CREATE TEMP TABLE reaction_keys AS
        WITH blocked AS (
            SELECT source_post_id AS post_id FROM action_keys WHERE blocks_source
            UNION SELECT post_id FROM topic_posts
        ), distinct_reactions AS (
            SELECT DISTINCT post_id, author, actor, layer FROM action_keys
            ANTI JOIN blocked USING (post_id) WHERE keep_reaction
        ), multilayer AS (
            SELECT post_id, author FROM distinct_reactions GROUP BY post_id, author
            HAVING min(layer) <> max(layer)
        )
        SELECT * FROM distinct_reactions SEMI JOIN multilayer USING (post_id, author);
        DROP TABLE action_keys;
    """)


def _extract(db, files, interactions, stage):
    db.execute(f"CREATE MACRO sampled(id) AS md5_number_lower(concat({SEED}, ':', id)) % 10 = 0")
    _retained(db, interactions)
    _reaction_keys(db, files["actions"], files["authored_text_candidates"])
    db.execute("""
        CREATE TEMP TABLE dated_posts AS
        WITH wanted AS (
            SELECT post_id, author FROM reaction_keys
            UNION SELECT post_id, author FROM topic_posts
        )
        SELECT a.post_id, a.user_id AS author, min(a.date) AS date
        FROM (SELECT post_id, user_id, date FROM read_parquet(?) WHERE lang_eng AND in_window) a
        SEMI JOIN wanted w ON a.post_id = w.post_id AND a.user_id = w.author
        GROUP BY a.post_id, a.user_id
    """, [files["authored_text"]])
    if db.execute("""
        SELECT count(*) FROM topic_posts ANTI JOIN dated_posts USING (post_id, author)
    """).fetchone()[0]:
        raise ValueError("Retained topic posts are missing publication dates from Pass 1.")
    queries = {
        "posts": """
            SELECT d.*, t.post_id IS NULL AND sampled(d.post_id) AS sampled,
                   coalesce(t.topic_israel_palestine, false) AS topic_israel_palestine,
                   coalesce(t.topic_russia_ukraine, false) AS topic_russia_ukraine
            FROM dated_posts d LEFT JOIN topic_posts t USING (post_id, author)
        """,
        "reactions": "SELECT * FROM reaction_keys SEMI JOIN dated_posts USING (post_id, author)",
    }
    return {name: db.execute(f"COPY ({query}) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
                             [str(stage / f"{name}.parquet")]).fetchone()[0]
            for name, query in queries.items()}


def run_comparison_extract(paths, *, project=PROJECT_ROOT):
    destination = comparison_directory(paths, project)
    source, manifest, _ = load_pass1_manifest(paths, project=project, check_raw=False)
    retained = [require_retained_interfaces(paths, topic, project=project) for topic in TOPICS]
    keys = {"pass1_reuse_key": manifest["reuse_key"], "pass2_manifest_sha256": retained[0][3], "seed": SEED}
    receipt = destination / "manifest.json"
    with run_lock(destination):
        if receipt.exists():
            saved = read_json(receipt)
            if all(saved.get(key) == value for key, value in keys.items()) and all(
                    (destination / f"{name}.parquet").is_file() for name in OUTPUTS):
                return receipt
            raise ValueError("Comparison extract inputs changed or files are missing. Use a fresh private comparison directory.")
        if manifest["scope"] != "full" or any(
                (digest, reuse) != (keys["pass2_manifest_sha256"], keys["pass1_reuse_key"])
                for _, _, _, digest, reuse in retained):
            raise ValueError("Comparison extraction requires matching full-archive Pass 1 and Pass 2 inputs.")
        files = manifest_files(source, manifest, TABLES)
        with (project / "config/pass2.toml").open("rb") as stream:
            settings = tomllib.load(stream)
        with TemporaryDirectory(prefix="wtad-comparison-", dir=destination) as scratch:
            stage = Path(scratch)
            config = {"memory_limit": f"{settings['memory_gb']}GB", "threads": settings["threads"],
                      "temp_directory": str(stage / "spill"), "preserve_insertion_order": "false"}
            try:
                with duckdb.connect(config=config) as db:
                    counts = _extract(db, files, [row[0] for row in retained], stage)
            except duckdb.Error:
                raise RuntimeError("DuckDB could not extract comparison posts from the private Parquet inputs.") from None
            hashes = {}
            for name in OUTPUTS:
                path = stage / f"{name}.parquet"
                hashes[path.name] = extract_file_hash(path)
                path.replace(destination / path.name)
        write_json(receipt, keys | {"row_counts": counts, "file_sha256": hashes})
    return receipt
