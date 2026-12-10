"""Recompute the follow-only RQ1 estimates and support with DuckDB."""

import argparse
from collections import defaultdict
import math
import sys

import duckdb
import numpy as np
import pyarrow as pa

from wtad import analysis_freeze
from wtad.analysis_inputs import require_retained_interfaces
from wtad.config import PROJECT_ROOT, load_paths
from wtad.follow_index import FollowIndex, private_directory
from wtad.pass1_state import read_json
from wtad.proximity import require_proximity


def _linked_pairs(db, index):
    candidates = defaultdict(set)
    for actor, author in db.sql("SELECT DISTINCT actor, target_author FROM common_scored").fetchall():
        candidates[actor].add(author)
        candidates[author].add(actor)
    actors = list(candidates)
    linked = set()
    for actor, position in zip(actors, np.searchsorted(index.users, actors), strict=True):
        if position < len(index.users) and index.users[position] == actor:
            for author in np.intersect1d(list(candidates[actor]), index.outgoing(position), assume_unique=True):
                linked.update(((actor, int(author)), (int(author), actor)))
    actors, authors = zip(*linked, strict=True) if linked else ([], [])
    return pa.table({"actor": pa.array(actors, type=pa.int64()), "target_author": pa.array(authors, type=pa.int64())})


def _post_summary(db, rows, left="reply", right="repost"):
    return db.execute(f"""
        SELECT count(*), count(DISTINCT target_author), 100 * avg(gap)
        FROM (
            SELECT target_author,
                avg(overlap_percentile) FILTER (WHERE layer = ?) -
                avg(overlap_percentile) FILTER (WHERE layer = ?) AS gap
            FROM ({rows})
            GROUP BY target_post_id, target_author
        ) WHERE gap IS NOT NULL
    """, [left, right]).fetchone()


def recompute(interactions, pairs, index):
    with duckdb.connect() as db:
        db.execute("""CREATE TEMP TABLE retained AS
            SELECT DISTINCT actor, target_author, target_post_id, layer
            FROM read_parquet(?) WHERE actor <> target_author
        """, [str(interactions)])
        db.execute("""CREATE TEMP TABLE common AS
            SELECT unnest([actor, target_author]) AS account, layer FROM retained
        """)
        db.execute("""CREATE TEMP TABLE scored AS
            SELECT r.*, p.* EXCLUDE (actor, target_author)
            FROM retained r JOIN read_parquet(?) p USING (actor, target_author)
            WHERE overlap_percentile IS NOT NULL
        """, [str(pairs)])
        db.execute("""CREATE TEMP TABLE common_scored AS
            WITH accounts AS (SELECT account FROM common GROUP BY account HAVING count(DISTINCT layer) = 3)
            SELECT * FROM scored WHERE actor IN (SELECT account FROM accounts)
                AND target_author IN (SELECT account FROM accounts)
        """)
        db.register("linked", _linked_pairs(db, index))
        db.execute("""CREATE TEMP TABLE tier_b AS
            SELECT * FROM common_scored ANTI JOIN linked USING (actor, target_author)
        """)
        db.execute("""CREATE TEMP TABLE published AS
            SELECT target_post_id, min(time) AS time, count(DISTINCT time) AS distinct_times
            FROM read_parquet(?) WHERE layer = 'repost' AND time_kind = 'source_post'
            GROUP BY target_post_id
        """, [str(interactions)])
        if db.execute("SELECT count(*) FROM published WHERE distinct_times > 1").fetchone()[0]:
            raise RuntimeError("Conflicting publication times for a target post in retained reposts.")

        common = "SELECT * FROM common_scored"
        summaries = {
            "primary": _post_summary(db, common),
            "tier_b": _post_summary(db, "SELECT * FROM tier_b"),
            "tier_a_on_tier_b_posts": _post_summary(db, """SELECT * FROM common_scored
                WHERE target_post_id IN (SELECT target_post_id FROM tier_b WHERE layer IN ('reply', 'repost')
                    GROUP BY target_post_id HAVING count(DISTINCT layer) = 2)"""),
            "secondary.quote_minus_repost": _post_summary(db, common, "quote", "repost"),
            "secondary.reply_minus_quote": _post_summary(db, common, "reply", "quote"),
            "secondary.far_share_difference": _post_summary(db, common),
            "robustness.all_retained": _post_summary(db, "SELECT * FROM scored"),
            "robustness.snapshot_window": _post_summary(db, """SELECT * FROM common_scored JOIN published USING (target_post_id)
                WHERE time >= 202401180000 AND time < 202403190000"""),
            "robustness.exclusive_reactors": _post_summary(db, """SELECT * FROM common_scored
                WHERE layer IN ('reply', 'repost')
                QUALIFY count(DISTINCT layer) OVER (PARTITION BY target_post_id, actor) = 1"""),
        }
        for field in ("adamic_adar_median", "jaccard_matched_median", "trimmed_overlap_median"):
            path = f"robustness.alternative_far_shares.{field}"
            variant = f"SELECT * FROM common_scored WHERE {field} IS NOT NULL"
            summaries[f"{path}.far_share_difference"] = _post_summary(db, variant)
            summaries[f"{path}.primary_far_share_on_same_posts"] = _post_summary(db, f"""{common}
                WHERE target_post_id IN (SELECT target_post_id FROM ({variant}) WHERE layer IN ('reply', 'repost')
                    GROUP BY target_post_id HAVING count(DISTINCT layer) = 2)""")
        return summaries


def main(argv=None, *, project=PROJECT_ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", required=True, choices=analysis_freeze.G2_TOPICS)
    topic = parser.parse_args(argv).topic
    try:
        analysis_freeze.require_follow_amendment((project / "analysis_plan.md").read_text(encoding="utf-8-sig"))
        paths = load_paths(project)
        interactions, _, _, digest, _ = require_retained_interfaces(paths, topic, project=project)
        pairs, _ = require_proximity(paths, topic, project, digest)
        result = read_json(project / "results" / f"follow_only_{topic}.json")
        summaries = recompute(interactions, pairs, FollowIndex(private_directory(paths, project) / "index"))
        consistent = True
        for name, (posts, authors, estimate) in summaries.items():
            recorded = result["rq1"]
            for key in name.split("."):
                recorded = recorded[key]
            support_agrees = recorded["posts"] == posts and recorded["authors"] == authors
            estimate_agrees = True
            if name in ("primary", "tier_b"):
                published = recorded["estimate"]
                if published is not None and type(published) not in (int, float):
                    raise ValueError(f"Invalid estimate for {name}.")
                print(f"{name} percentile points | recomputed {estimate} | result {published}")
                estimate_agrees = (estimate is published if None in (estimate, published)
                                   else math.isclose(estimate, published, rel_tol=0, abs_tol=1e-9))
            if not support_agrees or not estimate_agrees:
                print(f"Follow-only verification differs for {name}.", file=sys.stderr)
                consistent = False
        for contrast, name in (("reply_minus_repost", "primary"), ("quote_minus_repost", "secondary.quote_minus_repost"),
                               ("reply_minus_quote", "secondary.reply_minus_quote")):
            if any(item["posts"] != summaries[name][0] for item in result["same_post_contrasts"][contrast].values()):
                print(f"Follow-only same-post count differs for {contrast}.", file=sys.stderr)
                consistent = False
        return int(not consistent)
    except (OSError, KeyError, RuntimeError, ValueError, TypeError, duckdb.Error) as error:
        print(f"Follow-only verification failed. {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
