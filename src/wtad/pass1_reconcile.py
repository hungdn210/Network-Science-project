"""Reconcile pass 1 outputs in DuckDB and count the publisher's CSV independently."""

from collections import Counter
from contextlib import contextmanager
import gzip
from pathlib import Path
import shutil
from time import perf_counter
from uuid import uuid4

import duckdb

from .config import PROJECT_ROOT, DataPaths, load_pass1
from .pass1 import MEMBERS_PER_CHUNK, SCHEMAS, load_pass1_manifest, read_completed
from .pass1_state import RELEASE_MANIFEST, peak_rss_bytes, release_inputs, run_lock, write_json
from .pass1_text import Superset


PAPER = "https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0310330"
PUBLISHED_POSTS = 235_567_116  # Table 1, user posts.
EXPECTED_CSV_ROWS = 152_728_104
LAYERS = ("reply", "quote", "repost")
AUTHOR_FIELDS = ("replied_author", "thread_root_author", "reposted_author", "quoted_author")
CSV_FIELDS = ("user_id", *AUTHOR_FIELDS, "date")
NONNULL_GATE = " OR ".join(f"{field} IS NOT NULL" for field in AUTHOR_FIELDS)
TRUTHY_GATE = " OR ".join(f"COALESCE({field}, 0) <> 0" for field in AUTHOR_FIELDS)
ZERO_AUTHOR = " OR ".join(f"{field} = 0" for field in AUTHOR_FIELDS)
ID_SHARD_SIZE = 2_000_000
USER_SHARD_SIZE = 50_000
REFERENCES = """
    SELECT unnest([reply_to, quotes, repost_from]) AS ref_id,
           unnest([replied_author, quoted_author, reposted_author]) AS ref_author,
           unnest(['reply', 'quote', 'repost']) AS layer
    FROM posts
"""
IDENTITIES = "SELECT * FROM row_fingerprints WHERE post_id IS NOT NULL"


def literal(value: str | Path) -> str:
    return "'" + str(value).replace("'", "''") + "'"


@contextmanager
def scratch_directory(directory: Path):
    with run_lock(directory / "_reconcile"):
        for orphan in directory.glob("reconcile-*"):
            if orphan.is_dir() and not orphan.is_symlink():
                # A run killed by a restart leaves its scratch behind (several GB on the full release).
                shutil.rmtree(orphan, ignore_errors=True)
        scratch = directory / f"reconcile-{uuid4().hex}"
        scratch.mkdir()
        try:
            yield scratch
        finally:
            shutil.rmtree(scratch)


def count_csv(path: Path, scoped_users: set[bytes] | None = None, scoped_csv: Path | None = None) -> int:
    """Count physical records in the headerless numeric CSV, including a final unterminated row."""
    if scoped_users is None:
        with gzip.open(path, "rb") as stream:
            lines = 0
            last = b""
            while block := stream.read(8 * 1024**2):
                lines += block.count(b"\n")
                last = block[-1:]
        return lines + int(bool(last) and last != b"\n")

    with gzip.open(path, "rb") as stream, scoped_csv.open("wb") as output:
        lines = 0
        for line in stream:
            lines += 1
            if line.partition(b",")[0] in scoped_users:
                output.write(line)
    return lines


def register_tables(db, directory: Path, manifest: dict) -> None:
    chunks = [read_completed(directory, directory / "_chunks" / marker)
              for marker in manifest["member_ranges"]]
    for name, expected in manifest["row_counts"].items():
        if name not in SCHEMAS:
            raise ValueError(f"Unknown table in the extraction manifest: {name}")
        filenames = [
            literal(directory / name / chunk["files"][name]["name"]) for chunk in chunks
        ]
        db.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet([{', '.join(filenames)}])")
        actual = db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        if actual != expected:
            raise ValueError(f"Parquet row count differs from the manifest for {name}")


def post_totals(db, manifest: dict) -> dict:
    cur = db.execute(f"""
        SELECT count(*) AS rows, count(DISTINCT user_id) AS distinct_users,
               count(*) FILTER (WHERE user_id IS NULL) AS null_user_ids,
               count(*) FILTER (WHERE post_id IS NULL) AS null_post_ids,
               count(*) FILTER (WHERE post_id < 0) AS negative_post_ids,
               min(date) AS min_date, max(date) AS max_date,
               count(*) FILTER (WHERE date IS NULL) AS null_dates,
               count(*) FILTER (WHERE date IS NOT NULL AND NOT in_window) AS outside_window,
               count(*) FILTER (WHERE lang_eng) AS lang_eng_rows,
               count(*) FILTER (WHERE langs_null) AS null_langs_rows,
               count(*) FILTER (WHERE {NONNULL_GATE}) AS rows_with_any_target_author,
               count(*) FILTER (WHERE {TRUTHY_GATE}) AS rows_passing_publisher_gate,
               count(*) FILTER (WHERE {ZERO_AUTHOR}) AS rows_with_zero_target_author,
               count(*) FILTER (WHERE is_repost) AS repost_rows
        FROM posts
    """)
    names = [column[0] for column in cur.description]
    totals = dict(zip(names, cur.fetchone(), strict=True))
    rows = totals["rows"]
    return totals | {
        "members": manifest["members"], "published_rows": PUBLISHED_POSTS,
        "published_source": PAPER + "#pone.0310330.t001",
        "difference_from_published_rows": rows - PUBLISHED_POSTS if manifest["scope"] == "full" else None,
        "share_of_published_rows": rows / PUBLISHED_POSTS,
        "lang_eng_share": totals["lang_eng_rows"] / rows if rows else None,
        "null_langs_share": totals["null_langs_rows"] / rows if rows else None,
    }


def action_totals(db, posts: dict) -> tuple[dict, dict]:
    cursor = db.execute("""
        SELECT layer, count(*) AS actions,
               count(*) FILTER (WHERE list_contains(flags, 'dual_action')) AS dual_action,
               count(*) FILTER (WHERE list_contains(flags, 'inherited_reply')) AS carried_reply,
               count(*) FILTER (WHERE list_contains(flags, 'inherited_quote')) AS carried_quote,
               count(*) FILTER (WHERE list_contains(flags, 'inherited_reply')
                                   AND list_contains(flags, 'inherited_quote')) AS carried_dual,
               count(*) FILTER (WHERE list_contains(flags, 'self_edge')) AS self_edges,
               count(*) FILTER (WHERE source_post_id IS NULL OR source_post_id < 0) AS invalid_source_post_ids
        FROM actions GROUP BY layer
    """)
    names = [column[0] for column in cursor.description][1:]
    by_layer = {layer: dict.fromkeys(names, 0) for layer in LAYERS}
    for layer, *counts in cursor.fetchall():
        by_layer[layer] = dict(zip(names, counts, strict=True))
    reply, quote, repost = (by_layer[layer] for layer in LAYERS)
    dual = reply["dual_action"]
    if dual != quote["dual_action"] or repost["actions"] != posts["repost_rows"]:
        raise ValueError("Action flags and posts disagree about record types")
    types = {
        "authored_plain": posts["rows"] - repost["actions"] - reply["actions"] - quote["actions"] + dual,
        "authored_reply_only": reply["actions"] - dual,
        "authored_quote_only": quote["actions"] - dual,
        "authored_dual_action": dual,
        "repost_of_plain": repost["actions"] - repost["carried_reply"] - repost["carried_quote"] + repost["carried_dual"],
        "repost_of_reply_only": repost["carried_reply"] - repost["carried_dual"],
        "repost_of_quote_only": repost["carried_quote"] - repost["carried_dual"],
        "repost_of_dual_action": repost["carried_dual"],
    }
    return types, by_layer


def text_totals(db, dictionary: Superset, manifest: dict, authored_rows: int) -> dict:
    row_counts = manifest["row_counts"]
    excluded = manifest["excluded_authored_text"]
    if row_counts["authored_text"] != authored_rows - sum(excluded.values()):
        raise ValueError("Authored text row count differs from authored posts minus text exclusions")
    authored_hashes, repost_hashes, empty_hashes = db.execute("""
        SELECT count(text_sha1) FILTER (WHERE NOT is_repost),
               count(text_sha1) FILTER (WHERE is_repost),
               count(*) FILTER (WHERE text_sha1 = unhex(sha1('')))
        FROM posts
    """).fetchone()
    if (authored_hashes != authored_rows - excluded["null_or_missing"] or
            row_counts["other_text"] != repost_hashes + excluded["empty"] + excluded["whitespace_only"]):
        raise ValueError("Text hash counts disagree with retained text")
    counts = dict(db.execute("""
        SELECT unnest(matched_terms) AS term, count(*) FROM authored_text_candidates GROUP BY term
    """).fetchall())
    by_topic = {}
    for topic, terms in dictionary.topics.items():
        hits = db.execute("""
            SELECT count(*) FROM authored_text_candidates
            WHERE list_has_any(matched_terms, ?::VARCHAR[])
        """, [list(terms)]).fetchone()[0]
        by_topic[topic] = {"hit_rows": hits, "by_term": {term: counts.get(term, 0) for term in terms}}
    return {
        "authored_text_rows": row_counts["authored_text"], "excluded_authored_text": excluded,
        "candidate_rows": row_counts["authored_text_candidates"],
        "random_sample_rows": row_counts["random_text_sample"],
        "authored_hash_rows": authored_hashes, "repost_hash_rows": repost_hashes,
        "empty_text_hash_rows": empty_hashes, "other_text_rows": row_counts["other_text"],
        "by_topic": by_topic,
    }


def invalid_totals(db, manifest: dict, max_per_million: int) -> dict:
    classes = dict(db.execute(
        "SELECT error_class, count(*) FROM invalid_rows GROUP BY error_class ORDER BY error_class"
    ).fetchall())
    rows = sum(classes.values())
    total = manifest["row_counts"]["posts"] + rows
    if classes != manifest["invalid_by_class"] or total != manifest["input_rows"]:
        raise ValueError("Invalid row breakdown or input row count differs from the extraction manifest")
    return {"rows": rows, "input_rows": total, "by_error_class": classes,
            "share": rows / total if total else None, "max_rows_per_million": max_per_million,
            "stop_the_line": rows * 1_000_000 > total * max_per_million}


def partition(db, sql: str, destination: Path, key: str, size: int) -> dict[int, str]:
    db.execute(f"""
        COPY (SELECT *, {key} // {size} AS shard FROM ({sql}) WHERE {key} IS NOT NULL)
        TO {literal(destination)}
        (FORMAT PARQUET, PARTITION_BY (shard), COMPRESSION ZSTD, ROW_GROUP_SIZE 65536)
    """)
    return {
        int(folder.name.removeprefix("shard=")):
            f"SELECT * FROM read_parquet({literal(folder / '*.parquet')}, hive_partitioning=false)"
        for folder in destination.glob("shard=*")
    }


def audit_id_shard(db, identity_sql: str, reference_sql: str) -> tuple[dict, dict]:
    db.execute(f"""
        CREATE OR REPLACE TEMP VIEW identity_input AS {identity_sql};
        CREATE OR REPLACE TEMP TABLE identities AS
        SELECT post_id, count(*) AS rows, count(DISTINCT row_sha256) AS variants,
               count(DISTINCT user_id) AS authors
        FROM identity_input GROUP BY post_id;
    """)
    keys = ("distinct_post_ids", "min_post_id", "max_post_id", "exact_duplicate_rows",
            "different_content_extra_rows", "ids_with_repeated_rows", "ids_with_different_content",
            "ids_with_multiple_authors")
    identity = dict(zip(keys, db.execute("""
        SELECT count(*), min(post_id), max(post_id), coalesce(sum(rows - variants), 0),
               coalesce(sum(variants - 1), 0), count(*) FILTER (WHERE rows > 1),
               count(*) FILTER (WHERE variants > 1), count(*) FILTER (WHERE authors > 1)
        FROM identities
    """).fetchone(), strict=True))
    keys = ("non_null_reference_ids", "rows_with_matching_id", "rows_with_matching_author",
            "matched_id_missing_reference_author", "matched_id_with_multiple_authors",
            "matched_id_with_no_target_author")
    refs = {}
    for layer, *values in db.execute(f"""
        SELECT layer, count(*), count(i.post_id), count(a.post_id),
               count(*) FILTER (WHERE i.post_id IS NOT NULL AND r.ref_author IS NULL),
               count(*) FILTER (WHERE i.authors > 1),
               count(*) FILTER (WHERE i.authors = 0)
        FROM ({reference_sql}) AS r
        LEFT JOIN identities AS i ON r.ref_id = i.post_id
        LEFT JOIN (SELECT DISTINCT post_id, user_id FROM identity_input WHERE user_id IS NOT NULL) AS a
        ON r.ref_id = a.post_id AND r.ref_author = a.user_id
        WHERE r.ref_id IS NOT NULL
        GROUP BY layer
    """).fetchall():
        refs[layer] = dict(zip(keys, values, strict=True))
    return identity, refs


def id_audit(db, scratch: Path, rows: int, shard_size: int = ID_SHARD_SIZE) -> dict:
    if rows > shard_size:
        ids = partition(db, IDENTITIES, scratch / "ids", "post_id", shard_size)
        refs = partition(db, REFERENCES, scratch / "refs", "ref_id", shard_size)
        shards = [
            (ids.get(shard, IDENTITIES + " AND false"),
             refs.get(shard, f"SELECT * FROM ({REFERENCES}) WHERE false"))
            for shard in sorted(ids.keys() | refs.keys())
        ]
    else:
        shards = [(IDENTITIES, REFERENCES)]
    counters = Counter(dict.fromkeys((
        "distinct_post_ids", "exact_duplicate_rows", "different_content_extra_rows",
        "ids_with_repeated_rows", "ids_with_different_content", "ids_with_multiple_authors",
    ), 0))
    layer_counts = {
        layer: Counter(dict.fromkeys((
            "non_null_reference_ids", "rows_with_matching_id", "rows_with_matching_author",
            "matched_id_missing_reference_author", "matched_id_with_multiple_authors",
            "matched_id_with_no_target_author",
        ), 0)) for layer in LAYERS
    }
    minimum = maximum = None
    for identity_sql, reference_sql in shards:
        totals, refs_matched = audit_id_shard(db, identity_sql, reference_sql)
        low, high = totals.pop("min_post_id"), totals.pop("max_post_id")
        if low is not None:
            minimum = low if minimum is None else min(minimum, low)
            maximum = high if maximum is None else max(maximum, high)
        counters.update(totals)
        for layer, counts in refs_matched.items():
            layer_counts[layer].update(counts)

    stop = False
    for counts in layer_counts.values():
        matched = counts["rows_with_matching_id"]
        correct = counts["rows_with_matching_author"]
        wrong = matched - counts["matched_id_missing_reference_author"] - correct
        counts["rows_with_author_disagreement"] = wrong
        counts["author_consistency_share"] = correct / matched if matched else None
        stop |= wrong > 0
    return dict(counters) | {
        "gaps_from_zero_to_max": maximum + 1 - counters["distinct_post_ids"]
        if maximum is not None and minimum >= 0 else None,
        "repeat_rows": counters["exact_duplicate_rows"] + counters["different_content_extra_rows"],
        "stop_the_line": stop,
        "references": dict(layer_counts),
    }


def csv_relation(path: Path) -> str:
    columns = ", ".join(f"'{field}': 'BIGINT'" for field in CSV_FIELDS)
    return (f"SELECT * FROM read_csv({literal(path)}, columns={{{columns}}}, "
            "header=false, auto_detect=false, delim=',', nullstr='None')")


def csv_projection_difference(db, expected: str, actual: str) -> dict:
    columns = ", ".join(CSV_FIELDS)
    expected_count, csv_count, missing, extra, users = db.execute(f"""
        WITH differences AS (
            SELECT user_id, count(*) FILTER (WHERE expected) AS jsonl,
                   count(*) FILTER (WHERE NOT expected) AS csv
            FROM (SELECT {columns}, true AS expected FROM ({expected})
                  UNION ALL
                  SELECT {columns}, false AS expected FROM ({actual}))
            GROUP BY {columns}
        )
        SELECT coalesce(sum(jsonl), 0), coalesce(sum(csv), 0),
               coalesce(sum(greatest(jsonl - csv, 0)), 0),
               coalesce(sum(greatest(csv - jsonl, 0)), 0),
               count(DISTINCT user_id) FILTER (WHERE jsonl <> csv)
        FROM differences
    """).fetchone()
    return {"gate_rows": expected_count, "csv_rows": csv_count, "jsonl_only_rows": missing,
            "csv_only_rows": extra, "users_with_row_differences": users}


def interaction_audit(db, path: Path, scratch: Path, posts: dict, prefix: bool) -> dict:
    columns = ", ".join(CSV_FIELDS)
    expected = f"SELECT {columns} FROM posts WHERE {TRUTHY_GATE}"
    gate = posts["rows_passing_publisher_gate"]
    present = posts["rows_with_any_target_author"]
    if prefix:
        users = {str(user).encode("ascii") for user, in db.execute(
            "SELECT DISTINCT user_id FROM posts WHERE user_id IS NOT NULL"
        ).fetchall()}
        filtered_csv = scratch / "scoped.csv"
        csv_count = count_csv(path, users, filtered_csv)
        comparison = csv_projection_difference(db, expected, csv_relation(filtered_csv))
        compared = comparison["csv_rows"]
    else:
        csv_count = count_csv(path)
        compared = csv_count
        comparison = None
        if gate != csv_count:
            expected_shards = partition(db, expected, scratch / "expected_csv", "user_id", USER_SHARD_SIZE)
            actual = csv_relation(path)
            actual_shards = partition(db, actual, scratch / "actual_csv", "user_id", USER_SHARD_SIZE)
            comparison = Counter()
            for shard in sorted(expected_shards.keys() | actual_shards.keys()):
                comparison.update(csv_projection_difference(
                    db, expected_shards.get(shard, f"SELECT * FROM ({expected}) WHERE false"),
                    actual_shards.get(shard, f"SELECT * FROM ({actual}) WHERE false"),
                ))
            comparison.update(csv_projection_difference(
                db, f"SELECT * FROM ({expected}) WHERE user_id IS NULL",
                f"SELECT * FROM ({actual}) WHERE user_id IS NULL",
            ))
            comparison = dict(comparison)
    omitted = present - gate
    return {
        "csv_rows": csv_count, "expected_csv_rows": EXPECTED_CSV_ROWS,
        "csv_difference_from_expected_rows": csv_count - EXPECTED_CSV_ROWS,
        "rows_with_any_target_author": present,
        "rows_with_zero_target_author": posts["rows_with_zero_target_author"],
        "zero_only_author_rows_omitted_by_gate": omitted,
        "zero_author_rows_passing_gate": posts["rows_with_zero_target_author"] - omitted,
        "rows_passing_publisher_gate": gate,
        "comparison_scope": "csv_rows_for_users_observed_in_prefix" if prefix else "full_csv",
        "comparable_csv_rows": compared,
        "non_null_gate_difference_from_comparable_csv": present - compared,
        "publisher_gate_difference_from_comparable_csv": gate - compared,
        "projected_row_multiset_difference": comparison,
    }


def reconcile(paths: DataPaths, limit_members: int | None = None, *, project: Path = PROJECT_ROOT,
              members_per_chunk: int = MEMBERS_PER_CHUNK, shard_size: int = ID_SHARD_SIZE,
              trial_suffix: str = "") -> tuple[dict, Path]:
    tick = perf_counter()
    directory, manifest, inputs = load_pass1_manifest(
        paths, limit_members, project=project, members_per_chunk=members_per_chunk, trial_suffix=trial_suffix,
    )
    manifest_path = paths.derived / RELEASE_MANIFEST
    prefix = manifest["scope"] == "prefix"
    with scratch_directory(directory) as scratch:
        with duckdb.connect(config={
            "temp_directory": str(scratch / "duckdb"), "memory_limit": "3GB", "threads": 4,
            "preserve_insertion_order": False, "partitioned_write_max_open_files": 16,
        }) as db:
            register_tables(db, directory, manifest)
            posts = post_totals(db, manifest)
            types, actions = action_totals(db, posts)
            ids = id_audit(db, scratch, posts["rows"], shard_size)
            settings = load_pass1(project)
            dictionary = Superset(settings.superset_terms)
            texts = text_totals(db, dictionary, manifest, posts["rows"] - posts["repost_rows"])
            invalid = invalid_totals(db, manifest, settings.max_invalid_rows_per_million)
            interactions = interaction_audit(db, paths.raw / "interactions.csv.gz", scratch, posts, prefix)
    if release_inputs(paths.raw, manifest_path) != inputs:
        raise ValueError("Release inputs changed while reconciling")
    summary = {
        "scope": manifest["scope"], "limit_members": limit_members, "source_directory": directory.name,
        "posts": posts, "record_types": types, "actions_by_layer": actions,
        "id_space": ids, "interactions": interactions, "text": texts, "invalid_rows": invalid,
        "table_row_counts": manifest["row_counts"],
        "extraction_peak_rss_bytes": manifest["peak_rss_bytes"],
        "extraction_chunk_seconds": manifest["completed_chunk_seconds"],
        "compressed_bytes_read": manifest["compressed_bytes_read"],
        "parquet_bytes": manifest["parquet_bytes"],
        "reconciliation_seconds": perf_counter() - tick,
        "reconciliation_peak_rss_bytes": peak_rss_bytes(),
    }
    destination = project / "results/pass1_summary.json"
    destination.parent.mkdir(exist_ok=True)
    write_json(destination, summary)
    return summary, destination
