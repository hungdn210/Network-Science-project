from contextlib import closing
from datetime import UTC, datetime

from scripts import backfill_relay_gap as backfill
from wtad.live.sample import MICROSECOND, connect, window

GAP = (int(datetime(2026, 12, 17, 16, tzinfo=UTC).timestamp()) * MICROSECOND,
       int(datetime(2026, 12, 17, 23, tzinfo=UTC).timestamp()) * MICROSECOND)
def did(name):
    return f"did:plc:invented-{name}"


POST_URI = f"at://{did('author')}/app.bsky.feed.post/t55post"


def _stamp(micros):
    return datetime.fromtimestamp(micros / MICROSECOND, UTC).isoformat().replace("+00:00", "Z")


def _database(tmp_path):
    db = connect(tmp_path / "sample.sqlite", create=True)
    db.execute("INSERT INTO posts VALUES (?, ?, ?, ?, ?, ?, 0)",
               (POST_URI, did("author"), GAP[0] + 10 * MICROSECOND, "2026-12-17T16:00:10+00:00", 1, False))
    db.commit()
    return db


def _commit(seconds_after_gap, actor, path, record):
    body = {"time": _stamp(GAP[1] + seconds_after_gap * MICROSECOND), "repo": actor, "blocks": b"",
            "ops": [{"path": path, "action": "create", "cid": "cid1"}]}
    return body, (lambda blocks: (None, {"cid1": record}))


def _state():
    return {"seq": 0, "recovered": None, "counts": {"a_events": 0, "b_reactions": 0, "malformed": 0}}


def _rows(db, query):
    return [tuple(row) for row in db.execute(query)]


def _run(db, body, decode, state):
    start, stop = window()
    return backfill.handle_commit(db, body, state, GAP, None, start, stop, decode)


def test_first_commit_after_the_gap_keeps_its_reaction(tmp_path):
    with closing(_database(tmp_path)) as db:
        state = _state()
        body, decode = _commit(1, did("reposter"), "app.bsky.feed.repost/t55r", {"subject": {"uri": POST_URI}})
        _run(db, body, decode, state)
        assert state["recovered"] == {POST_URI}
        assert state["counts"] == {"a_events": 0, "b_reactions": 1, "malformed": 0}
        assert _rows(db, "SELECT layer, target FROM reactions") == [("repost", POST_URI)]


def test_resumed_run_starts_after_the_gap(tmp_path):
    with closing(_database(tmp_path)) as db:
        state = _state()
        record = {"text": "t55 synthetic reply", "createdAt": "2026-12-18T00:00:00+00:00", "langs": ["en"],
                  "reply": {"parent": {"uri": POST_URI}, "root": {"uri": POST_URI}}}
        body, decode = _commit(3600, did("replier"), "app.bsky.feed.post/t55p", record)
        _run(db, body, decode, state)
        assert state["counts"]["malformed"] == 0 and state["counts"]["b_reactions"] == 1
        assert _rows(db, "SELECT layer, target FROM reactions") == [("reply", POST_URI)]
        assert db.execute("SELECT count(*) FROM posts").fetchone()[0] == 1


def test_commit_before_the_gap_is_skipped(tmp_path):
    with closing(_database(tmp_path)) as db:
        state = _state()
        body = {"time": _stamp(GAP[0] - MICROSECOND), "repo": did("early"), "blocks": b"", "ops": []}
        assert backfill.handle_commit(db, body, state, GAP, None, *window(), None) == GAP[0] - MICROSECOND
        assert state["recovered"] is None and state["counts"]["malformed"] == 0
