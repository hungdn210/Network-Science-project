"""Write the aggregate record of the 17 December stream gap of the December sample and how it was filled.

Reads the private sample database read-only and writes totals only to results/live_2026_gap_fill.json.
Run:  uv run --locked python scripts/live_gap_record.py
"""

from contextlib import closing
from datetime import UTC, datetime
from hashlib import file_digest
import json
import sqlite3

from wtad.config import PROJECT_ROOT
from wtad.live.sample import HOUR, POST_WINDOW, REACTION_AGE, TOPICS, coverage, private_directory, topic_flag
from wtad.pass1_state import write_json

# The relay replay ran twice. These counts come from the two private run logs, because the database keeps
# one combined entry. Run 1 stopped before it reached the stream position and run 2 resumed from there.
RUNS = (
    {"run": 1, "run_on_utc_day": "2026-12-19", "relay_from_utc": "2026-12-17T16:05:08Z",
     "relay_to_utc": "2026-12-19T07:32:52Z", "phase_a_events": 2_795_533, "phase_b_reactions": 9_375, "malformed": 1},
    {"run": 2, "run_on_utc_day": "2026-12-20", "relay_from_utc": "2026-12-19T07:32:52Z",
     "relay_to_utc": "2026-12-19T12:15:09Z", "phase_a_events": 0, "phase_b_reactions": 175, "malformed": 1},
)
GAP_ROW_REMOVED_UTC = "2026-12-20T13:37Z"


def _utc(micros):
    return datetime.fromtimestamp(micros / 1_000_000, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def record(db, digest):
    metadata = json.loads(db.execute("SELECT value FROM metadata WHERE key = 'gap_backfill'").fetchone()[0])
    (gap_start, gap_end), = metadata["removed_gap_rows"]
    phase_b_until = metadata["phase_b_until"]
    in_gap = "time_us BETWEEN ? AND ?"
    posts = {}
    for topic in TOPICS:
        flag = topic_flag(topic)
        total = db.execute("SELECT count(*) FROM posts WHERE topics & ?", (flag,)).fetchone()[0]
        gap = db.execute(f"SELECT count(*) FROM posts WHERE topics & ? AND {in_gap}", (flag, gap_start, gap_end)).fetchone()[0]
        posts[topic] = {"before_fill": total - gap, "from_relay": gap, "after_fill": total}
    gap_posts = db.execute(f"SELECT count(*), sum(deleted), sum(topics = 3) FROM posts WHERE {in_gap}",
                           (gap_start, gap_end)).fetchone()
    reactions = {}
    for layer, relay, stream in db.execute(f"""
            SELECT r.layer, sum(r.time_us <= ?), sum(r.time_us > ?) FROM reactions r
            JOIN posts p ON p.uri = r.target WHERE p.{in_gap} GROUP BY r.layer ORDER BY r.layer""",
            (phase_b_until, phase_b_until, gap_start, gap_end)):
        reactions[layer] = {"reaction_time_up_to_relay_end": relay, "reaction_time_after_relay_end": stream}
    now = coverage(db)
    gap_hours = (gap_end - gap_start) / HOUR
    return {
        "post_window_utc": [POST_WINDOW[0].isoformat(), POST_WINDOW[1].isoformat()],
        "hours": {"post_intake": (POST_WINDOW[1] - POST_WINDOW[0]).total_seconds() / 3600,
                  "reactions_after_last_post": REACTION_AGE / HOUR, "covered_after_fill": now["hours_covered"],
                  "covered_before_fill": now["hours_covered"] - gap_hours, "gap": gap_hours},
        "gap_utc": [_utc(gap_start), _utc(gap_end)],
        "membership_time": ("Stream event time (Jetstream time_us) for stream events; the relay commit time for "
                            "events replayed from the relay. Post creation times do not decide membership."),
        "relay": {"source": metadata["source"], "phase_b_until_utc": _utc(phase_b_until), "runs": list(RUNS),
                  "malformed_total": sum(run["malformed"] for run in RUNS),
                  "database_entry": {key: metadata[key] for key in ("a_events", "b_reactions", "malformed")}},
        "posts_by_topic": posts,
        "posts_in_gap": {"all": gap_posts[0], "in_both_topics": gap_posts[2], "deleted": gap_posts[1]},
        "reactions_to_gap_posts": reactions,
        "gap_row": {"removed_utc": GAP_ROW_REMOVED_UTC, "kept_in": "metadata.gap_backfill.removed_gap_rows",
                    "stream_gaps_now": now["stream_gaps"]},
        "notes": [
            "Phase A replayed every post and repost event of the gap with the harvest code. Phase B added reactions "
            "to posts recovered in phase A and applied deletions until the stream harvest's position at the time.",
            "In each run the logs count one malformed operation, at the first commit after the gap end, which was "
            "read before the recovered posts were known (fixed on 22 December). The logs do not show which event "
            "or target it was. It matters only if it was a reaction to a recovered post.",
            "The database entry combines both runs but keeps the malformed count of one run.",
            "The phase counters count qualifying operations that the replay attempted. Rows are stored with "
            "INSERT OR IGNORE, so a repeated row is stored once.",
            "posts_by_topic and posts_in_gap count the stored posts whose stream or relay time lies inside the gap "
            "span; before_fill is the current total minus these posts. reactions_to_gap_posts splits the stored "
            "reactions to these posts, including rows marked deleted, by time. These are counts of stored rows, "
            "not of inserts by source.",
            "After the fill the gap row was removed with the owner's approval, so the coverage count reads 216 hours.",
        ],
        "generation": {"day_utc": datetime.now(UTC).date().isoformat(), "database_sha256": digest,
                       "generating_command": "python scripts/live_gap_record.py"},
    }


def main():
    path = private_directory(PROJECT_ROOT) / "sample.sqlite"
    with path.open("rb") as handle:
        digest = file_digest(handle, "sha256").hexdigest()
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        payload = record(db, digest)
    output = PROJECT_ROOT / "results" / "live_2026_gap_fill.json"
    write_json(output, payload)
    print(output.name)


if __name__ == "__main__":
    main()
