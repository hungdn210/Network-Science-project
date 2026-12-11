"""Harvest topical Jetstream posts and their reactions without retaining text."""

import asyncio
from contextlib import closing
from datetime import datetime
from hashlib import blake2b
import json
from urllib.parse import urlencode

from ..config import PROJECT_ROOT, SUPERSET_TERMS_FILE
from ..pass1_state import run_lock
from ..pass2_text import Dictionaries
from .sample import (HOUR, LAYERS, MICROSECOND, POST, REACTION_AGE, REPOST, TOPICS, connect,
                     now_us, private_directory, topic_flag, window)

ENDPOINT = "wss://jetstream2.us-east.bsky.network/subscribe"
COMMIT_EVERY = 20_000
WAITING = 600 * MICROSECOND


def _uri_parts(value):
    if not isinstance(value, str) or not value.startswith("at://"):
        raise ValueError
    parts = value[5:].split("/")
    if len(parts) != 3 or not all(parts):
        raise ValueError
    return parts


def _targets(collection, record):
    if collection == REPOST:
        yield "repost", record["subject"]["uri"]
        return
    if "reply" in record:
        yield "reply", record["reply"]["parent"]["uri"]
    embed = record.get("embed")
    if isinstance(embed, dict):
        if embed.get("$type") == "app.bsky.embed.record":
            yield "quote", embed["record"]["uri"]
        elif embed.get("$type") == "app.bsky.embed.recordWithMedia":
            yield "quote", embed["record"]["record"]["uri"]


def _create(db, event_us, actor, collection, key, record, dictionaries, start, stop):
    targets = [(layer, target, _uri_parts(target)) for layer, target in _targets(collection, record)]
    if collection == POST:
        body, created = record["text"], record["createdAt"]
        tags = record.get("langs", [])
        if (not isinstance(body, str) or not isinstance(created, str) or not isinstance(tags, list)
                or any(not isinstance(tag, str) for tag in tags)):
            raise ValueError
        if start <= event_us < stop and any(tag == "en" or tag.startswith("en-") for tag in map(str.lower, tags)):
            hits = dictionaries.study_hits(body)
            flags = sum(topic_flag(topic) for topic in TOPICS if hits & dictionaries.terms[topic]["strict"])
            if flags:
                if datetime.fromisoformat(created).utcoffset() is None:
                    raise ValueError
                uri = f"at://{actor}/{collection}/{key}"
                db.execute("INSERT OR IGNORE INTO posts VALUES (?, ?, ?, ?, ?, ?, 0)",
                           (uri, actor, event_us, created, flags, "reply" in record))
                db.execute("""
                    INSERT OR IGNORE INTO reactions
                    SELECT w.layer, w.actor, w.collection, w.rkey, w.target, w.time_us, w.deleted
                    FROM waiting_reactions w JOIN posts p ON p.uri = w.target
                    WHERE w.target = ? AND w.actor != p.author AND w.time_us BETWEEN p.time_us AND p.time_us + ?
                """, (uri, REACTION_AGE))
                db.execute("DELETE FROM waiting_reactions WHERE target = ?", (uri,))
    for layer, target, (target_actor, target_collection, _) in targets:
        if target_actor == actor or target_collection != POST:
            continue
        post = db.execute("SELECT time_us FROM posts WHERE uri = ?", (target,)).fetchone()
        args = (layer, actor, collection, key, target, event_us)
        if post is None:
            db.execute("""
                INSERT OR IGNORE INTO waiting_reactions(layer, actor, collection, rkey, target, time_us)
                VALUES (?, ?, ?, ?, ?, ?)
            """, args)
        elif post[0] <= event_us <= post[0] + REACTION_AGE:
            db.execute("INSERT OR IGNORE INTO reactions VALUES (?, ?, ?, ?, ?, ?, 0)", args)


def _event(db, event, event_us, dictionaries, start, stop):
    kind = event["kind"]
    if kind in ("account", "identity") or event_us < start:
        return
    if kind != "commit":
        raise ValueError
    commit = event["commit"]
    collection, operation = commit["collection"], commit["operation"]
    if collection not in (POST, REPOST) or operation == "update":
        return
    actor, key = event["did"], commit["rkey"]
    if not isinstance(actor, str) or not actor.startswith("did:") or not isinstance(key, str) or not key:
        raise ValueError
    if operation == "create":
        _create(db, event_us, actor, collection, key, commit["record"], dictionaries, start, stop)
    elif operation == "delete":
        if collection == POST:
            db.execute("UPDATE posts SET deleted = 1 WHERE uri = ?", (f"at://{actor}/{collection}/{key}",))
        db.execute("UPDATE reactions SET deleted = 1 WHERE actor = ? AND collection = ? AND rkey = ?",
                   (actor, collection, key))
        db.execute("UPDATE waiting_reactions SET deleted = 1 WHERE actor = ? AND collection = ? AND rkey = ?",
                   (actor, collection, key))
    else:
        raise ValueError


def _decode(raw):
    try:
        event = raw if isinstance(raw, dict) else json.loads(raw)
        stamp = event["time_us"]
        if type(stamp) is int and 0 <= stamp < 2**63:
            return event, stamp
    except (KeyError, TypeError, ValueError, RecursionError):
        pass
    return None, None


def _fingerprint(raw):
    if isinstance(raw, dict):
        raw = json.dumps(raw, sort_keys=True)
    return blake2b(raw.encode() if isinstance(raw, str) else raw, digest_size=16).hexdigest()


class _Batch:
    def __init__(self, db):
        self.db = db
        self.cursor, self.first, self.events, self.malformed, boundary = db.execute(
            "SELECT cursor, first_event, events, malformed, boundary FROM harvest").fetchone()
        self.boundary = set(json.loads(boundary))
        self.requested = self.cursor
        self.connected = False
        self.size = 0

    def accept(self, raw, stamp):
        if stamp is not None:
            if not self.connected:
                self.connected = True
                if stamp - self.requested > 300 * MICROSECOND:
                    self.db.execute("INSERT OR IGNORE INTO gaps VALUES (?, ?)", (self.requested, stamp))
                    print("Warning: first stream event is more than five minutes after the requested cursor.", flush=True)
            if self.first is None:
                self.first = stamp
            if stamp >= self.cursor:
                if stamp > self.cursor:
                    self.cursor = stamp
                    self.boundary.clear()
                key = _fingerprint(raw)
                if key in self.boundary:
                    return False
                self.boundary.add(key)
        self.events += 1
        self.size += 1
        return True

    def commit(self):
        # The stream is close to time order, so a reaction can precede its post only briefly.
        self.db.execute("DELETE FROM waiting_reactions WHERE time_us < ?", (self.cursor - WAITING,))
        self.db.execute("UPDATE harvest SET cursor=?, first_event=?, events=?, malformed=?, boundary=? WHERE id=1",
                        (self.cursor, self.first, self.events, self.malformed, json.dumps(sorted(self.boundary))))
        self.db.commit()
        self.size = 0


def _configure_window(db, start, stop):
    previous = db.execute("SELECT value FROM metadata WHERE key='post_window'").fetchone()
    if previous is not None:
        old_start, old_stop = json.loads(previous[0])
        if old_start != start or old_stop > stop:
            raise ValueError("The live post window can only be extended at its end.")
        if old_stop == stop:
            return
    with db:
        if previous is not None:
            db.execute("UPDATE harvest SET cursor=?, boundary='[]' WHERE cursor >= ?", (old_stop, old_stop))
        db.execute("INSERT OR REPLACE INTO metadata VALUES ('post_window', ?)", (json.dumps([start, stop]),))


async def harvest(db, events, dictionaries, *, now=now_us, commit_every=COMMIT_EVERY,
                  retry_errors=(OSError, TimeoutError), sleep=asyncio.sleep):
    """The event source takes a cursor and yields Jetstream frames asynchronously."""
    start, stop = window()
    end = stop + REACTION_AGE
    _configure_window(db, start, stop)
    delay = 1
    while True:
        batch = _Batch(db)
        if batch.cursor >= end:
            return _summary(db)
        stream = events(batch.cursor)
        try:
            async for raw in stream:
                event, stamp = _decode(raw)
                if batch.accept(raw, stamp):
                    try:
                        if event is None:
                            raise ValueError
                        if stamp < end:
                            _event(db, event, stamp, dictionaries, start, stop)
                    except (KeyError, TypeError, ValueError, AttributeError):
                        batch.malformed += 1
                if stamp is not None and stamp >= end:
                    db.execute("DELETE FROM waiting_reactions")
                    break
                if batch.size >= commit_every:
                    batch.commit()
                    delay = 1
                if stamp is not None and 0 <= now() - stamp < 120 * MICROSECOND:
                    break
            batch.commit()
            return _summary(db)
        except retry_errors:
            db.rollback()
        finally:
            if hasattr(stream, "aclose"):
                await stream.aclose()
        print("Stream disconnected. Reconnecting from the saved cursor.", flush=True)
        await sleep(delay)
        delay = min(60, 2 * delay)


def _summary(db):
    cursor, first, events, malformed = db.execute(
        "SELECT cursor, first_event, events, malformed FROM harvest").fetchone()
    return {
        "hours_replayed": 0 if first is None else (cursor - first) / HOUR,
        "events": events, "malformed_events": malformed,
        "posts": {topic: db.execute("SELECT count(*) FROM posts WHERE topics & ?", (topic_flag(topic),)).fetchone()[0]
                  for topic in TOPICS},
        "reactions": {layer: db.execute("SELECT count(*) FROM reactions WHERE layer = ?", (layer,)).fetchone()[0]
                      for layer in LAYERS},
        "stream_gaps": db.execute("SELECT count(*) FROM gaps").fetchone()[0],
    }


def run(project=PROJECT_ROOT):
    directory = private_directory(project)
    try:
        from websockets.asyncio.client import connect as websocket
        from websockets.exceptions import WebSocketException
    except ImportError:
        raise RuntimeError("Use uv run --locked --with websockets==15.0.1 python -m wtad live-harvest.") from None

    async def events(cursor):
        query = urlencode([("wantedCollections", POST), ("wantedCollections", REPOST), ("cursor", cursor)])
        async with websocket(f"{ENDPOINT}?{query}", ping_interval=None, logger=_quiet_logger()) as ws:
            async for message in ws:
                yield message
        raise ConnectionError

    dictionaries = Dictionaries(project / "config/dictionaries_v0.toml", project / SUPERSET_TERMS_FILE)
    with run_lock(directory / "harvest"), closing(connect(directory / "sample.sqlite", create=True)) as db:
        print(json.dumps(asyncio.run(harvest(db, events, dictionaries,
                                            retry_errors=(OSError, TimeoutError, WebSocketException))), indent=2))


def _quiet_logger():
    # Protocol debug logging can include incoming post text.
    from logging import Logger

    logger = Logger("wtad.live_harvest")
    logger.disabled = True
    return logger
