"""Private storage and the frozen sampling rules for the December stream."""

from collections import defaultdict
from datetime import UTC, datetime
from hashlib import blake2b
from heapq import nsmallest
from itertools import groupby
import sqlite3

from ..analysis_freeze import G2_TOPICS as TOPICS
from ..config import load_paths

POST_WINDOW = (datetime(2026, 12, 11, tzinfo=UTC), datetime(2026, 12, 18, tzinfo=UTC))
MICROSECOND = 1_000_000
HOUR = 3600 * MICROSECOND
REACTION_AGE = 48 * HOUR
SEED = 20261212
CAP = 10
LAYERS = ("reply", "repost", "quote")
CONTRASTS = {
    "quote_minus_repost": ("quote", "repost"),
    "reply_minus_repost": ("reply", "repost"),
    "reply_minus_quote": ("reply", "quote"),
}
COHORT_CONTRASTS = {f"cohort_{name}": layers for name, layers in CONTRASTS.items()}
STATUSES = ("pending", "complete", "too_many", "unavailable")
POST = "app.bsky.feed.post"
REPOST = "app.bsky.feed.repost"

SCHEMA = """
CREATE TABLE IF NOT EXISTS harvest (
    id INTEGER PRIMARY KEY CHECK (id = 1), cursor INTEGER NOT NULL,
    first_event INTEGER, events INTEGER NOT NULL DEFAULT 0,
    malformed INTEGER NOT NULL DEFAULT 0, boundary TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS posts (
    uri TEXT PRIMARY KEY, author TEXT NOT NULL, time_us INTEGER NOT NULL,
    created_at TEXT NOT NULL, topics INTEGER NOT NULL, is_reply INTEGER NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS reactions (
    layer TEXT NOT NULL, actor TEXT NOT NULL, collection TEXT NOT NULL,
    rkey TEXT NOT NULL, target TEXT NOT NULL, time_us INTEGER NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (actor, collection, rkey, layer, target)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS reactions_target ON reactions(target, layer, actor);
CREATE TABLE IF NOT EXISTS waiting_reactions (
    layer TEXT NOT NULL, actor TEXT NOT NULL, collection TEXT NOT NULL,
    rkey TEXT NOT NULL, target TEXT NOT NULL, time_us INTEGER NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (target, actor, collection, rkey, layer)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS waiting_record ON waiting_reactions(actor, collection, rkey);
CREATE TABLE IF NOT EXISTS gaps (
    requested INTEGER NOT NULL, first_event INTEGER NOT NULL,
    PRIMARY KEY (requested, first_event)
);
CREATE TABLE IF NOT EXISTS follows (
    did TEXT PRIMARY KEY, status TEXT NOT NULL, time_us INTEGER NOT NULL,
    follow_count INTEGER, follows BLOB, list_count INTEGER
);
"""


def micros(value):
    return (value - datetime(1970, 1, 1, tzinfo=UTC)) // datetime.resolution


def window():
    return tuple(map(micros, POST_WINDOW))


def now_us():
    return micros(datetime.now(UTC))


def private_directory(project):
    root = load_paths(project).root
    directory = (root / "live_2026").resolve()
    if root.is_relative_to(project.resolve()) or directory.is_relative_to(project.resolve()):
        raise ValueError("Live collection requires a data root outside the repository.")
    return directory


def connect(path, *, create=False):
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.is_file():
        raise ValueError("No live sample exists. Run live-harvest first.")
    db = sqlite3.connect(path, timeout=60)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA temp_store=MEMORY")
    if create:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        db.execute("INSERT OR IGNORE INTO harvest(id, cursor) VALUES (1, ?)", (window()[0],))
        db.commit()
    return db


def topic_flag(topic):
    return 1 << TOPICS.index(topic)


def needed_posts(db, topic, now):
    return posts_and_cohort(db, topic, now)[0]


def posts_and_cohort(db, topic, now):
    start, stop = window()
    rows = db.execute("""
        SELECT p.uri, p.author, r.layer, r.actor
        FROM posts p JOIN reactions r ON r.target = p.uri
        WHERE p.topics & ? AND p.time_us >= ? AND p.time_us < ? AND p.time_us <= ?
          AND NOT p.deleted AND NOT r.deleted AND r.actor != p.author
          AND r.time_us BETWEEN p.time_us AND p.time_us + ?
        GROUP BY p.uri, r.layer, r.actor ORDER BY p.uri
    """, (topic_flag(topic), start, stop, now - REACTION_AGE, REACTION_AGE))
    posts = {}
    participants = {layer: set() for layer in LAYERS}
    for uri, group in groupby(rows, key=lambda row: row["uri"]):
        layers = defaultdict(list)
        for _, author, layer, actor in group:
            layers[layer].append(actor)
            participants[layer].update((author, actor))
        if len(layers) >= 2:
            posts[uri] = author, {
                layer: nsmallest(CAP, actors, key=lambda actor: (
                    blake2b(f"{SEED}:{uri}:{layer}:{actor}".encode()).digest(), actor))
                for layer, actors in layers.items()
            }
    return posts, set.intersection(*participants.values())


def cohort_posts(posts, cohort):
    return {uri: (author, {layer: members for layer, actors in layers.items()
                          if (members := [actor for actor in actors if actor in cohort])})
            for uri, (author, layers) in posts.items() if author in cohort}


def post_accounts(post):
    author, layers = post
    return {author, *(actor for actors in layers.values() for actor in actors)}


def needed_accounts(posts):
    return set().union(*(post_accounts(post) for post in posts.values()))


def account_info(db, accounts):
    return {did: (status, follow_count, list_count) for did, status, follow_count, list_count in
            db.execute("SELECT did, status, follow_count, list_count FROM follows") if did in accounts}


def coverage(db):
    start, stop = window()
    cursor, first_event, events, malformed = db.execute(
        "SELECT cursor, first_event, events, malformed FROM harvest").fetchone()
    end = max(start, min(cursor, stop + REACTION_AGE)) if first_event is not None else start
    gaps = [(max(start, a), min(end, b)) for a, b in
            db.execute("SELECT requested, first_event FROM gaps ORDER BY requested")]
    covered, boundary = end - start, start
    for left, right in gaps:
        covered -= max(0, right - max(left, boundary))
        boundary = max(boundary, right)
    return {"hours_covered": covered / HOUR, "stream_gaps": len(gaps),
            "events": events, "malformed_events": malformed}
