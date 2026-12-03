"""Compare the v3 interactions CSV against the released post multiset."""

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb

from .config import PROJECT_ROOT
from .pass1_reconcile import CSV_FIELDS, TRUTHY_GATE, csv_relation, literal, partition
from .pass1_state import run_lock


PAPER_POST_ROWS = 235_567_116
EVENT_DATE = date(2023, 10, 7)
FLOOR_SIZE = 50_000
COLUMNS = ", ".join(CSV_FIELDS)


def diff_sql(csv_sql, jsonl_sql):
    return f"""
        SELECT {COLUMNS},
               count(*) FILTER (WHERE in_csv) AS csv_count,
               count(*) FILTER (WHERE NOT in_csv) AS jsonl_count,
               greatest(csv_count - jsonl_count, 0) AS csv_only,
               greatest(jsonl_count - csv_count, 0) AS jsonl_only
        FROM (
            SELECT {COLUMNS}, true AS in_csv FROM ({csv_sql})
            UNION ALL
            SELECT {COLUMNS}, false AS in_csv FROM ({jsonl_sql})
        )
        GROUP BY {COLUMNS}
    """


def summarize_time(rows):
    monthly = defaultdict(lambda: [0, 0])
    weekly = defaultdict(lambda: [0, 0])
    combinations = defaultdict(lambda: [0, 0])
    for day_number, reply, root, quote, repost, total, absent in rows:
        combination = "+".join(
            key for key, present in (("reply", reply), ("root", root), ("quote", quote), ("repost", repost))
            if present
        ) or "none"
        combinations[combination][0] += total
        combinations[combination][1] += absent
        if day_number is None:
            month = "undated"
        else:
            day = date.fromisoformat(str(day_number))
            month = day.isoformat()[:7]
            offset = (day - EVENT_DATE).days // 7
            if -12 <= offset < 12:
                week = (EVENT_DATE + timedelta(days=7 * offset)).isoformat()
                weekly[week][0] += total
                weekly[week][1] += absent
        monthly[month][0] += total
        monthly[month][1] += absent

    def table(data):
        return {key: {"csv_rows": total, "csv_only_rows": absent,
                      "csv_only_share": absent / total if total else None}
                for key, (total, absent) in sorted(data.items())}

    return table(monthly), table(weekly), table(combinations)


def add_comparisons(result):
    """Summarize temporal heterogeneity and candidate actions before topic filtering."""
    from scipy.stats import chi2

    months = [row for month, row in result["monthly_by_csv_date"].items()
              if month != "undated" and row["csv_rows"]]
    total = sum(row["csv_rows"] for row in months)
    absent = sum(row["csv_only_rows"] for row in months)
    share = absent / total if total else None
    if len(months) > 1 and share and share < 1:
        statistic = sum(
            (row["csv_only_rows"] - row["csv_rows"] * share) ** 2 /
            (row["csv_rows"] * share * (1 - share))
            for row in months
        )
        result["monthly_uniformity_diagnostic"] = {
            "pearson_statistic": statistic, "degrees_of_freedom": len(months) - 1,
            "p_value_under_independent_rows": float(chi2.sf(statistic, len(months) - 1)),
            "caution": "The full-release counts are descriptive. The nominal reference ignores within-account dependence.",
        }
    layer_counts = {layer: Counter() for layer in ("reply", "quote", "repost")}
    for combination, metrics in result["csv_reference_field_combinations"].items():
        fields = set(combination.split("+"))
        for layer in ({"repost"} if "repost" in fields else fields & {"reply", "quote"}):
            layer_counts[layer].update({key: metrics[key] for key in ("csv_rows", "csv_only_rows")})
    result["candidate_action_rows_by_layer"] = {
        layer: dict(counts) | {"csv_only_share": counts["csv_only_rows"] / counts["csv_rows"]
                               if counts["csv_rows"] else None}
        for layer, counts in layer_counts.items()
    }
    return result


def timeline_sql():
    return """
        SELECT d.user_id,
               sum(csv_only) AS missing_rows,
               coalesce(any_value(t.valid_rows), 0) AS valid_rows,
               sum(csv_only) FILTER (WHERE d.date < t.first_date) AS before,
               sum(csv_only) FILTER (WHERE d.date > t.last_date) AS after,
               sum(csv_only) FILTER (WHERE d.date BETWEEN t.first_date AND t.last_date) AS within,
               sum(csv_only) FILTER (WHERE d.date IS NULL OR t.first_date IS NULL) AS unplaced,
               coalesce(bool_or(t.invalid_overlap), false)
                   OR bool_or(u.user_id IS NOT NULL) AS invalid_overlap
        FROM differences d
        LEFT JOIN timelines t ON d.user_id = t.user_id
        LEFT JOIN invalid_users u ON d.user_id = u.user_id
        WHERE csv_only > 0
        GROUP BY d.user_id
    """


def _write_omission_accounts(path, accounts):
    path = path.resolve()
    if path.is_relative_to(PROJECT_ROOT) or path.exists():
        raise ValueError("Choose a new private omission-account file outside the repository.")
    with run_lock(path.parent), TemporaryDirectory(dir=path.parent) as directory:
        if path.exists():
            raise ValueError("The private omission-account file already exists.")
        staged = Path(directory) / path.name
        staged.write_text("".join(f"{user}\n" for (user,) in accounts), encoding="utf-8")
        staged.replace(path)


def audit(root, scratch, output, coverage_exclusions=None):
    begin = perf_counter()
    inputs = root / "derived/pass1"
    manifest = json.loads((inputs / "pass1_manifest.json").read_text(encoding="utf-8"))
    if manifest["scope"] != "full":
        raise ValueError("The release audit requires a full pass-1 manifest.")
    scratch.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(config={
        "memory_limit": "4GB", "threads": 4, "preserve_insertion_order": False,
        "temp_directory": str(scratch / "tmp"), "partitioned_write_max_open_files": 16,
    }) as db:
        posts = f"read_parquet({literal(inputs / 'posts/*.parquet')})"
        invalid = f"read_parquet({literal(inputs / 'invalid_rows/*.parquet')})"
        db.execute(f"CREATE TEMP VIEW posts AS SELECT * FROM {posts}")
        # Only aggregate sufficient statistics enter the report directory.
        db.execute(f"""
            CREATE TEMP TABLE invalid_members AS SELECT DISTINCT member_ordinal FROM {invalid};
            CREATE TEMP TABLE invalid_users AS
            SELECT DISTINCT try_cast(regexp_extract(member_name, '([0-9]+)[.]jsonl$', 1) AS BIGINT) AS user_id
            FROM {invalid};
            CREATE TEMP TABLE account_stats (
                user_id BIGINT, missing_rows BIGINT, valid_rows BIGINT, before BIGINT,
                after BIGINT, within BIGINT, unplaced BIGINT, invalid_overlap BOOLEAN
            );
        """)
        post_rows = db.execute("SELECT count(*) FROM posts").fetchone()[0]
        if post_rows != manifest["row_counts"]["posts"]:
            raise ValueError("Pass-1 posts row count disagrees with the completed manifest.")

        def shards(sql, name):
            dest = scratch / name
            marker = dest / "_complete"
            if marker.is_file():
                return {int(path.name.split("=")[1]):
                        f"SELECT * FROM read_parquet({literal(path / '*.parquet')}, hive_partitioning=false)"
                        for path in dest.glob("shard=*")}
            if dest.exists():
                raise OSError(f"Incomplete partition directory {dest}. Use a fresh scratch directory.")
            result = partition(db, f"SELECT *, coalesce(user_id, -1) AS shard_id FROM ({sql})",
                               dest, "shard_id", FLOOR_SIZE)
            marker.touch()
            return result

        print("Partitioning the publisher interaction CSV", flush=True)
        csv_shards = shards(csv_relation(root / "Failla_Rossetti_v3/interactions.csv.gz"), "csv")
        print("Partitioning the released post references", flush=True)
        post_shards = shards(
            f"SELECT {COLUMNS}, member_ordinal FROM posts", "posts"
        )
        calendar = defaultdict(lambda: [0, 0])
        missing_layer = Counter()
        totals = Counter()
        empty = "SELECT 0::BIGINT AS " + ", 0::BIGINT AS ".join(CSV_FIELDS)
        empty = f"{empty}, 0::BIGINT AS member_ordinal WHERE false"
        keys = sorted(csv_shards.keys() | post_shards.keys())
        for index, key in enumerate(keys, 1):
            csv_sql = csv_shards.get(key, empty)
            post_sql = post_shards.get(key, empty)
            db.execute(f"""
                CREATE OR REPLACE TEMP TABLE differences AS
                {diff_sql(csv_sql, f'SELECT {COLUMNS} FROM ({post_sql}) WHERE {TRUTHY_GATE}')};
                CREATE OR REPLACE TEMP TABLE timelines AS
                SELECT user_id, count(*) valid_rows, min(date) first_date, max(date) last_date,
                       bool_or(i.member_ordinal IS NOT NULL) OR bool_or(u.user_id IS NOT NULL) invalid_overlap
                FROM ({post_sql}) p LEFT JOIN invalid_members i USING (member_ordinal)
                LEFT JOIN invalid_users u USING (user_id) GROUP BY user_id;
                INSERT INTO account_stats {timeline_sql()};
            """)
            for values in db.execute("""
                SELECT date // 10000, replied_author IS NOT NULL,
                       thread_root_author IS NOT NULL, quoted_author IS NOT NULL,
                       reposted_author IS NOT NULL, sum(csv_count), sum(csv_only)
                FROM differences GROUP BY ALL
            """).fetchall():
                day, reply, thread, quote, repost, n, missing = values
                group = (day, reply, thread, quote, repost)
                calendar[group][0] += n
                calendar[group][1] += missing
                for layer, included in (("repost", repost), ("reply", reply and not repost),
                                        ("quote", quote and not repost)):
                    if included:
                        missing_layer[layer] += missing
            totals.update(dict(zip(
                ("csv", "jsonl_gate", "csv_only", "jsonl_only"),
                db.execute("""SELECT coalesce(sum(csv_count),0), coalesce(sum(jsonl_count),0),
                                     coalesce(sum(csv_only),0), coalesce(sum(jsonl_only),0)
                              FROM differences""").fetchone(), strict=True,
            )))
            if index % 10 == 0 or index == len(keys):
                print(f"Compared {index}/{len(keys)} account partitions", flush=True)

        names = ("affected_users", "absent_users", "present_users", "missing_rows_absent_users",
                 "before_present_range", "after_present_range", "inside_present_range",
                 "unplaced_present_rows", "min", "median", "p90", "p95", "p99", "max",
                 "users_matching_invalid_member", "missing_rows_matching_invalid_member")
        accounts = dict(zip(names, db.execute("""
            SELECT count(user_id), count(user_id) FILTER (WHERE valid_rows = 0),
                   count(user_id) FILTER (WHERE valid_rows > 0),
                   sum(missing_rows) FILTER (WHERE valid_rows = 0 AND user_id IS NOT NULL),
                   sum(before) FILTER (WHERE valid_rows > 0),
                   sum(after) FILTER (WHERE valid_rows > 0),
                   sum(within) FILTER (WHERE valid_rows > 0),
                   sum(unplaced) FILTER (WHERE valid_rows > 0),
                   min(missing_rows), median(missing_rows), quantile_cont(missing_rows, .90),
                   quantile_cont(missing_rows, .95), quantile_cont(missing_rows, .99), max(missing_rows),
                   count(user_id) FILTER (WHERE invalid_overlap),
                   sum(missing_rows) FILTER (WHERE invalid_overlap)
            FROM account_stats WHERE user_id IS NOT NULL
        """).fetchone(), strict=True))
        accounts = {key: 0 if value is None else value for key, value in accounts.items()}
        top10 = db.execute("""SELECT coalesce(sum(missing_rows), 0) FROM
                             (SELECT missing_rows FROM account_stats WHERE user_id IS NOT NULL
                              ORDER BY missing_rows DESC LIMIT 10)""").fetchone()[0]
        accounts["top10_share_of_csv_only_rows"] = top10 / totals["csv_only"] if totals["csv_only"] else None
        accounts["csv_only_rows_without_user"] = db.execute(
            "SELECT coalesce(sum(missing_rows), 0) FROM account_stats WHERE user_id IS NULL"
        ).fetchone()[0]
        accounts["present_users_by_date_pattern"] = dict(db.execute("""
            SELECT concat_ws('+',
                       CASE WHEN before > 0 THEN 'before' END,
                       CASE WHEN within > 0 THEN 'inside' END,
                       CASE WHEN after > 0 THEN 'after' END,
                       CASE WHEN unplaced > 0 THEN 'unplaced' END
                   ) AS pattern, count(*) FROM account_stats
            WHERE user_id IS NOT NULL AND valid_rows > 0 GROUP BY pattern ORDER BY pattern
        """).fetchall())
        invalid_count, invalid_member_count = db.execute(
            f"SELECT count(*), count(DISTINCT member_ordinal) FROM {invalid}"
        ).fetchone()
        omissions = (db.execute("SELECT user_id FROM account_stats WHERE user_id IS NOT NULL ORDER BY user_id").fetchall()
                     if coverage_exclusions is not None else None)
    monthly, weekly, combos = summarize_time((*group, *counts) for group, counts in calendar.items())
    if totals != {"csv": 152_728_104, "jsonl_gate": 151_431_319,
                  "csv_only": 1_296_785, "jsonl_only": 0} or accounts["affected_users"] != 16_193:
        raise ValueError(f"Counts disagree with independent reconciliation: {dict(totals)}")
    result = {
        "dataset": "10.5281/zenodo.14669616", "scope": "full",
        "post_archive": {"valid_rows": post_rows, "paper_processed_rows": PAPER_POST_ROWS,
                         "paper_minus_archive": PAPER_POST_ROWS - post_rows,
                         "invalid_rows": invalid_count, "members_with_invalid_rows": invalid_member_count},
        "csv_reconciliation": dict(totals), "accounts": accounts, "monthly_by_csv_date": monthly,
        "weekly_by_csv_date_starting_relative_to_2023_10_07": weekly,
        "csv_reference_field_combinations": combos,
        "maximum_added_actions_by_layer_before_filters": dict(missing_layer),
        "elapsed_seconds": round(perf_counter() - begin, 2),
    }
    output.write_text(json.dumps(add_comparisons(result), indent=2) + "\n", encoding="utf-8")
    if coverage_exclusions is not None:
        _write_omission_accounts(coverage_exclusions, omissions)
    print(f"Reconciled {totals['csv']:,} CSV rows, including {totals['csv_only']:,} CSV-only rows", flush=True)
    print(f"Aggregate output written to {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("results/release_gap.json"))
    parser.add_argument("--run-name", help="Use a new scratch subdirectory after an interrupted partition.")
    parser.add_argument("--coverage-exclusions", type=Path, help="Write the omission-account list to a new private file.")
    args = parser.parse_args()
    scratch = args.data_root / "derived/diagnostics/t11"
    if args.run_name:
        if not args.run_name.isascii() or not args.run_name.isalnum():
            parser.error("--run-name must use only ASCII letters and digits")
        scratch = scratch / args.run_name
    audit(args.data_root, scratch, args.output, args.coverage_exclusions)


if __name__ == "__main__":
    main()
