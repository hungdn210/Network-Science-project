import asyncio
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email.message import Message
from hashlib import blake2b, file_digest
import json
from urllib.error import HTTPError
import zlib

import numpy as np
import pytest

from wtad import cli, follow_null, proximity
from wtad.config import PROJECT_ROOT
from wtad.live import analysis, follows, harvest, randomization, sample, support
from wtad.live.index import build_index
from wtad.pass2_text import Dictionaries

IP, RU = sample.TOPICS
POST, REPOST = sample.POST, sample.REPOST
START, STOP = sample.window()
END = STOP + sample.REACTION_AGE
LATE = sample.micros(datetime(2026, 12, 23, tzinfo=UTC))
SECRET = "text-canary-never-in-storage"


def did(name):
    return f"did:plc:invented-{name}"


def uri(actor, key):
    return f"at://{did(actor)}/{POST}/{key}"


def event(actor, key, stamp, record=None, *, collection=POST, operation="create"):
    return {"time_us": stamp, "kind": "commit", "did": did(actor), "commit": {
        "collection": collection, "operation": operation, "rkey": key, "record": record,
    }}


def post(actor, key, stamp, text="Gaza", langs=("en",), **fields):
    return event(actor, key, stamp, {"text": f"{text} {SECRET}", "langs": list(langs),
                                     "createdAt": "2026-12-11T00:00:00Z", **fields})


def reply(actor, key, stamp, parent, *, root=None, **fields):
    return post(actor, key, stamp, "", (), reply={"parent": {"uri": parent}, "root": {"uri": root or parent}}, **fields)


def repost(actor, key, stamp, target):
    return event(actor, key, stamp, {"subject": {"uri": target}}, collection=REPOST)


def quote_embed(target, media=False):
    record = {"uri": target}
    return {"$type": "app.bsky.embed.recordWithMedia", "record": {"record": record}} if media else {
        "$type": "app.bsky.embed.record", "record": record}


def delete(actor, key, stamp, collection=POST):
    return event(actor, key, stamp, operation="delete", collection=collection)


@pytest.fixture(scope="module")
def dictionaries():
    return Dictionaries(PROJECT_ROOT / "config/dictionaries_v0.toml", PROJECT_ROOT / "config/superset_terms.toml")


def run_stream(db, dictionaries, events, *, batch=20_000, cursors=None, now=lambda: END + sample.HOUR):
    async def stream(cursor):
        if cursors is not None:
            cursors.append(cursor)
        for frame in events:
            if isinstance(frame, BaseException):
                raise frame
            yield frame

    return asyncio.run(harvest.harvest(db, stream, dictionaries, now=now, commit_every=batch))


def save_list(db, name, targets, status="complete", count=None):
    data = zlib.compress(json.dumps(list(map(did, targets))).encode()) if status == "complete" else None
    size = len(set(targets) - {name}) if status == "complete" else None
    db.execute("INSERT INTO follows VALUES (?, ?, ?, ?, ?, ?)", (did(name), status, END, count, data, size))


def test_posts_private_strict_language_hashtags_and_window(tmp_path, dictionaries):
    path = tmp_path / "sample.sqlite"
    with closing(sample.connect(path, create=True)) as db:
        report = run_stream(db, dictionaries, [
            post("a", "before", START - 1), post("a", "lower-edge", START, "#FreeGaza #StandWithUkraine", ("EN-us",)),
            post("a", "wrong-lang", START + 1, "Gaza", ("Enochian",)), post("a", "broad", START + 2, "Israel Russia"),
            post("a", "missing-lang", START + 3, "Gaza", ()), post("a", "upper-edge", STOP),
            post("a", "last", STOP - 1, "Ukraine", ("pl", "en"), reply={"parent": {"uri": uri("b", "p")}},
                 embed=quote_embed(f"at://{did('b')}/app.bsky.feed.generator/example")),
            event("a", "update", STOP - 1, {"text": "Gaza"}, operation="update"), "broken json",
        ])
        assert [tuple(r) for r in db.execute("SELECT time_us, topics, is_reply FROM posts ORDER BY time_us")] == [
            (START, 3, 0), (STOP - 1, 2, 1)]
        assert report["posts"] == {IP: 1, RU: 2}
        assert report["malformed_events"] == 1
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert all(SECRET.encode() not in file.read_bytes() for file in tmp_path.iterdir())
    assert SECRET.encode() not in path.read_bytes()


def test_reaction_edges_out_of_order_duplicate_actors_and_deletions(tmp_path, dictionaries):
    a, b = uri("a", "p"), uri("b", "p")
    exact = START + sample.REACTION_AGE
    with closing(sample.connect(tmp_path / "sample.sqlite", create=True)) as db:
        run_stream(db, dictionaries, [
            repost("c", "first", START + 2, a), post("a", "p", START), post("b", "p", START + 1),
            reply("c", "dual", START + 2, a, embed=quote_embed(b, media=True)),
            post("d", "plain", START + 3, "", (), embed=quote_embed(a)),
            reply("e", "root", START + 4, uri("nobody", "parent"), root=a),
            repost("a", "self", START + 5, a), repost("c", "second", START + 6, a),
            repost("f", "exact", exact, a), repost("g", "too-late", exact + 1, a),
            repost("f", "before", START - 1, a), delete("c", "first", exact + 2, REPOST),
            delete("e", "unrelated", exact + 3), delete("b", "p", exact + 4),
            delete("d", "plain", exact + 5), {"time_us": END, "kind": "account"},
        ])
        rows = {tuple(row) for row in db.execute("SELECT layer, rkey, target, deleted FROM reactions")}
        assert rows == {("repost", "first", a, 1), ("reply", "dual", a, 0), ("quote", "dual", b, 0),
                        ("quote", "plain", a, 1), ("repost", "exact", a, 0), ("repost", "second", a, 0)}
        assert db.execute("SELECT deleted FROM posts WHERE uri=?", (b,)).fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM waiting_reactions").fetchone()[0] == 0
        sampled = sample.needed_posts(db, IP, END)[a][1]
        assert sampled["reply"] == [did("c")] and set(sampled["repost"]) == {did("c"), did("f")}


def _contents(db):
    return [tuple(tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY 1, 2"))
            for table in ("harvest", "posts", "reactions", "waiting_reactions", "gaps")]


def test_restart_rolls_back_rows_and_cursor_then_recovers_without_duplicates(tmp_path, dictionaries):
    class Killed(BaseException):
        pass

    first = post("a", "post", START)
    second = repost("b", "repost", START + 1, uri("a", "post"))
    same_time = reply("c", "reply", START + 1, uri("a", "post"))
    later = post("d", "later", START + 2)
    path = tmp_path / "restarted.sqlite"
    with closing(sample.connect(path, create=True)) as db, pytest.raises(Killed):
        run_stream(db, dictionaries, [first, second, same_time, Killed()], batch=2)
    with closing(sample.connect(path)) as db, closing(sample.connect(tmp_path / "clean.sqlite", create=True)) as clean:
        assert db.execute("SELECT cursor, events FROM harvest").fetchone()[:] == (START + 1, 2)
        assert db.execute("SELECT count(*) FROM reactions").fetchone()[0] == 1
        cursors = []
        run_stream(db, dictionaries, [second, same_time, later], batch=2, cursors=cursors)
        run_stream(clean, dictionaries, [first, second, same_time, later], batch=2)
        assert cursors == [START + 1]
        assert _contents(db) == _contents(clean)


def test_stream_gaps_retry_and_live_edge(tmp_path, dictionaries, capsys):
    late = START + 301 * sample.MICROSECOND
    pauses, cursors = [], []

    async def stream(cursor):
        cursors.append(cursor)
        if len(cursors) == 1:
            yield post("a", "one", late)
            raise ConnectionError
        yield post("a", "one", late)
        yield post("a", "two", late + 1)
        pytest.fail("read beyond the live edge")

    async def pause(delay):
        pauses.append(delay)

    with closing(sample.connect(tmp_path / "sample.sqlite", create=True)) as db:
        asyncio.run(harvest.harvest(db, stream, dictionaries, commit_every=1, sleep=pause,
                                    now=lambda: late + 120 * sample.MICROSECOND))
        assert tuple(db.execute("SELECT requested, first_event FROM gaps").fetchone()) == (START, late)
        assert cursors == [START, late] and pauses == [1]
        assert db.execute("SELECT events FROM harvest").fetchone()[0] == 2
    assert "more than five minutes" in capsys.readouterr().out


def test_manual_window_extension_replays_from_old_end(tmp_path, dictionaries, monkeypatch):
    path = tmp_path / "sample.sqlite"
    added = post("a", "extension", STOP)
    with closing(sample.connect(path, create=True)) as db:
        run_stream(db, dictionaries, [post("a", "first", START), added, {"time_us": END, "kind": "account"}])
        assert db.execute("SELECT count(*) FROM posts").fetchone()[0] == 1
        start, stop = sample.POST_WINDOW
        monkeypatch.setattr(sample, "POST_WINDOW", (start, stop + timedelta(days=1)))
        with pytest.raises(ValueError, match="harvest"):
            analysis._check(db, END + 24 * sample.HOUR, pilot=False, incomplete=False)
        cursors = []
        run_stream(db, dictionaries, [added, {"time_us": END + 24 * sample.HOUR, "kind": "account"}], cursors=cursors)
        analysis._check(db, END + 24 * sample.HOUR, pilot=False, incomplete=False)
        assert cursors == [STOP]
        assert db.execute("SELECT count(*) FROM posts").fetchone()[0] == 2


class FakeClock:
    tick = 0.

    def now(self):
        return self.tick

    def pause(self, seconds):
        self.tick += seconds


def test_follows_pages_resume_retry_limit_and_statuses(tmp_path, dictionaries):
    clock, calls = FakeClock(), []
    a = uri("a", "sample")

    def http(method, params):
        calls.append((method, params, clock.now()))
        if method.endswith("getProfiles"):
            return {"profiles": [{"did": actor, "followsCount": 50_001 if actor == did("b") else 3}
                                 for _, actor in params if actor != did("c")]}
        if len(calls) == 2:
            headers = Message()
            headers["Retry-After"] = "3"
            headers["ratelimit-reset"] = "102"
            raise HTTPError("", 429, "", headers, None)
        assert dict(params)["limit"] == 100
        if "cursor" not in dict(params):
            return {"follows": [{"did": did("x")}, {"did": dict(params)["actor"]}], "cursor": "next"}
        return {"follows": [{"did": did("x")}, {"did": did("y")}]}

    with closing(sample.connect(tmp_path / "sample.sqlite", create=True)) as db:
        run_stream(db, dictionaries, [post("a", "sample", START), reply("b", "reply", START + 1, a),
                                       repost("c", "repost", START + 2, a), repost("d", "repost", START + 3, a)])
        args = dict(now=lambda: END, http=http, clock=clock.now, wall=lambda: 100, pause=clock.pause)
        assert follows.download(db, IP, limit=2, **args) == 2
        assert calls[2][2] - calls[1][2] >= 3
        first_run = len(calls)
        assert [r[0] for r in db.execute("SELECT status FROM follows ORDER BY did")] == ["complete", "too_many"]
        assert follows.download(db, IP, **args) == 2
        assert follows.download(db, IP, **args) == 0
        assert [r[0] for r in db.execute("SELECT status FROM follows ORDER BY did")] == [
            "complete", "too_many", "unavailable", "complete"]
        assert all(json.loads(zlib.decompress(blob)) == [did("x"), did("y")] and size == 2 for blob, size in
                   db.execute("SELECT follows, list_count FROM follows WHERE status='complete'"))
        assert all(b[2] - a[2] >= .125 for i, (a, b) in enumerate(zip(calls, calls[1:]), 1) if i != first_run)


def test_incomplete_page_is_pending_after_twenty_failures(tmp_path, dictionaries):
    clock, failures = FakeClock(), 0
    target = uri("a", "sample")

    def http(method, params):
        nonlocal failures
        if method.endswith("getProfiles"):
            return {"profiles": [{"did": did("a"), "followsCount": 2}]}
        if "cursor" not in dict(params):
            return {"follows": [{"did": did("x")}], "cursor": "next"}
        failures += 1
        raise HTTPError("", 503, "", None, None)

    def resumed(method, params):
        assert method.endswith("getFollows") and "cursor" not in dict(params)
        return {"follows": [{"did": did("x")}, {"did": did("y")}]}

    with closing(sample.connect(tmp_path / "sample.sqlite", create=True)) as db:
        run_stream(db, dictionaries, [post("a", "sample", START), reply("b", "r", START + 1, target),
                                       repost("c", "r", START + 1, target)])
        options = dict(limit=1, now=lambda: END, clock=clock.now, pause=clock.pause)
        with pytest.raises(RuntimeError, match="20 consecutive"):
            follows.download(db, IP, http=http, **options)
        assert failures == 20
        assert tuple(db.execute("SELECT status, follows, list_count FROM follows").fetchone()) == ("pending", None, None)
        assert follows.download(db, IP, http=resumed, **options) == 1
        assert tuple(db.execute("SELECT status, list_count FROM follows").fetchone()) == ("complete", 2)


def test_one_refused_account_is_unavailable_and_a_run_of_refusals_stops(tmp_path, dictionaries):
    clock = FakeClock()
    target = uri("a", "sample")
    refused = {did("b")}

    def http(method, params):
        if method.endswith("getProfiles"):
            return {"profiles": [{"did": actor, "followsCount": 1} for _, actor in params]}
        if dict(params)["actor"] in refused:
            raise HTTPError("", 400, "", None, None)
        return {"follows": [{"did": did("x")}]}

    options = dict(http=http, now=lambda: END, clock=clock.now, pause=clock.pause)
    with closing(sample.connect(tmp_path / "sample.sqlite", create=True)) as db:
        run_stream(db, dictionaries, [post("a", "sample", START), reply("b", "r", START + 1, target),
                                       repost("c", "r", START + 1, target)])
        assert follows.download(db, IP, **options) == 3
        assert dict(map(tuple, db.execute("SELECT did, status FROM follows"))) == {
            did("a"): "complete", did("b"): "unavailable", did("c"): "complete"}
    with closing(sample.connect(tmp_path / "broken.sqlite", create=True)) as db:
        events = [post("a", "sample", START)]
        for i in range(10):
            events += [reply(f"d{i}", "r", START + 1, target), repost(f"e{i}", "r", START + 1, target),
                       post(f"f{i}", "q", START + 1, "", (), embed=quote_embed(target))]
        run_stream(db, dictionaries, events)
        refused.update(sample.needed_accounts(sample.needed_posts(db, IP, END)))
        with pytest.raises(RuntimeError, match="20 consecutive"):
            follows.download(db, IP, **options)


def test_old_waiting_reactions_are_dropped(tmp_path, dictionaries):
    unknown = uri("nobody", "p")
    with closing(sample.connect(tmp_path / "sample.sqlite", create=True)) as db:
        run_stream(db, dictionaries, [repost("a", "old", START, unknown), repost("a", "new", START + 300 * sample.MICROSECOND, unknown),
                                       post("b", "later", START + 601 * sample.MICROSECOND)], batch=1)
        assert [row[0] for row in db.execute("SELECT rkey FROM waiting_reactions")] == ["new"]


def test_reactor_cap_is_stable_under_arrival_order(tmp_path, dictionaries):
    target = uri("a", "p")
    events = [repost(str(i), "p", START + 1, target) for i in range(24)]
    expected = sorted((did(str(i)) for i in range(24)), key=lambda actor: blake2b(
        f"20261212:{target}:repost:{actor}".encode()).digest())[:10]
    for name, order in (("forward", events), ("reverse", events[::-1])):
        with closing(sample.connect(tmp_path / f"{name}.sqlite", create=True)) as db:
            run_stream(db, dictionaries, [post("a", "p", START), reply("b", "reply", START + 1, target), *order])
            posts = sample.needed_posts(db, IP, END)
            assert posts[target][1]["repost"] == expected
            assert sample.needed_accounts(posts) == {did("a"), did("b"), *expected}


def test_support_cli_is_blind_and_matches_counts(tmp_path, dictionaries, monkeypatch, capsys):
    project = tmp_path / "project"
    private = tmp_path / "data"
    path = private / "live_2026/sample.sqlite"
    monkeypatch.setenv("WTAD_DATA_ROOT", str(private))
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)
    monkeypatch.setattr(support, "now_us", lambda: END)
    a = uri("a", "p")
    with closing(sample.connect(path, create=True)) as db:
        run_stream(db, dictionaries, [post("a", "p", START), reply("b", "reply", START + 1, a),
                                       repost("c", "repost", START + 2, a),
                                       post("d", "quote", START + 3, "", (), embed=quote_embed(a)),
                                       post("e", "deleted", START + 4), delete("e", "deleted", START + 5)])
        for name in ("a", "c", "d"):
            save_list(db, name, ["x"], count=1)
        save_list(db, "b", [], count=0)
        db.commit()
    assert cli.main(["live-support", "--topic", IP]) == 0
    result = json.loads((path.parent / f"support_{IP}.json").read_text())
    assert json.loads(capsys.readouterr().out) == result
    assert result["posts"] == 2 and result["deleted_posts"] == 1 and result["stream_gaps"] == 0
    assert result["needed_accounts"] == 4 and result["follow_rows"] == 4
    assert result["usable_list_share"] == .75 and result["follow_count_distribution"] == {"0": 1, "1": 3}
    for layers, values in result["layer_combinations"].items():
        assert values["before_follow_lists"] == {"posts": 1, "authors": 1}
        assert values["with_nonempty_lists"] == {"posts": int(layers == "quote+repost"),
                                                "authors": int(layers == "quote+repost")}

    def check_keys(value):
        if isinstance(value, dict):
            assert all("score" not in key and "gap" not in key or key == "stream_gaps" for key in value)
            for child in value.values():
                check_keys(child)

    check_keys(result)


def _analysis_fixture(path, dictionaries):
    with closing(sample.connect(path, create=True)) as db:
        events = []
        for i in range(40):
            author = f"author-{i % 2}"
            target = uri(author, f"p{i}")
            events.extend([post(author, f"p{i}", START), reply(f"reply-{i}", "reply", START + 1, target),
                           repost(f"repost-{i}", "repost", START + 1, target),
                           post(f"quote-{i}", "quote", START + 1, "", (), embed=quote_embed(target))])
            save_list(db, f"reply-{i}", ["x", "y", author] if i == 0 else ["x", "y"])
            save_list(db, f"repost-{i}", ["x", "z"])
            save_list(db, f"quote-{i}", ["m", "n"])
        for i in range(2):
            save_list(db, f"author-{i}", ["x", "y", f"author-{i}", "y"])
        db.commit()
        run_stream(db, dictionaries, [*events, {"time_us": END, "kind": "account"}])


def test_analysis_pilot_matches_proximity_hand_contrasts_and_preserves_degrees(tmp_path, dictionaries, monkeypatch):
    private = tmp_path / "data"
    project = tmp_path / "project"
    project.mkdir()
    (project / "analysis_plan.md").write_text("Invented fixture for section 14\n")
    path = private / "live_2026/sample.sqlite"
    _analysis_fixture(path, dictionaries)
    monkeypatch.setenv("WTAD_DATA_ROOT", str(private))
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)
    with closing(sample.connect(path)) as db:
        with pytest.raises(ValueError, match="must have passed"):
            analysis._check(db, END - 1, pilot=False, incomplete=False)
        with pytest.raises(ValueError, match="synthetic"):
            analysis._check(db, END, pilot=True, incomplete=False)
        with pytest.raises(ValueError, match="500 posts"):
            analysis._prepare(db, IP, END, tmp_path, pilot=False, incomplete=False)
        db.execute("INSERT INTO metadata VALUES ('synthetic', '1')")
        db.commit()
        posts = sample.needed_posts(db, IP, END)
        accounts = sample.needed_accounts(posts)
        scratch = tmp_path / "reference"
        scratch.mkdir()
        index, numbers = build_index(db, sample.account_info(db, accounts), accounts, scratch)
        _, numeric = analysis._numeric_posts(posts, numbers)
        pairs = {pair for layers in numeric.values() for actors in layers.values() for pair in actors}
        rows = list(proximity.score_pairs(index, pairs))
        proximity.assign_strata(rows)
        assert {row["common_followees"] for row in rows} == {0, 1, 2}
        assert {row["overlap_percentile"] for row in rows} == {1 / 6, 1 / 2, 5 / 6}
        assert all(len(set(index.outgoing(i))) == 2 + (actor == numbers[did("reply-0")])
                   for i, actor in enumerate(index.users))

    assert cli.main(["live-analysis", "--topic", IP, "--pilot"]) == 0
    output = project / "results" / f"live_2026_{IP}.json"
    raw = output.read_bytes()
    assert all(value not in raw for value in (b"did:", b"at://", SECRET.encode(), b"T00:00:00"))
    result = json.loads(raw)
    with path.open("rb") as database:
        assert result["generation"]["database_sha256"] == file_digest(database, "sha256").hexdigest()
    assert result["mode"] == "pilot"
    assert result["decision"]["all_accounts"] in {"Repeated", "Partly repeated", "Not repeated"}
    assert result["decision"]["cohort"] == "Too few posts"
    assert result["estimates"]["quote_minus_repost"]["estimate"] == pytest.approx(-100 / 3)
    assert result["estimates"]["reply_minus_repost_no_direct_follow"]["posts"] == 39
    assert result["direct_links"]["reply"]["either"] == 2.5
    outcome = result["null"]
    assert outcome["contrasts"]["quote_minus_repost"]["observed_gap"] == pytest.approx(-100 / 3)
    assert outcome["enumeration"]["passed"] and len(outcome["chains"]) == 4
    assert all(all(draw["checks"].values()) for chain in outcome["chains"] for draw in chain["draws"])
    assert outcome["contrasts"]["quote_minus_repost"]["tail_probability"] is None


def test_spawned_null_worker_reads_compact_arrays(tmp_path):
    network = follow_null._network(np.array([0, 1, 2]), [np.array([3, 4]), np.array([3]), np.array([4])])
    pairs = np.array([[1, 0], [2, 0]], dtype=np.int32)
    cells = {"example": (np.array([0, 1, 2]), np.array([0, 1], dtype=np.int32))}
    schedule = replace(follow_null._DEFAULT_SCHEDULE, chains=1, draws=1)
    chains = randomization._chains(network, pairs, cells, schedule, tmp_path, pilot=False)
    assert all(chains[0]["draws"][0]["checks"].values())


def test_incomplete_date_and_entire_post_exclusion(tmp_path, dictionaries, monkeypatch):
    path = tmp_path / "sample.sqlite"
    _analysis_fixture(path, dictionaries)
    monkeypatch.setattr(analysis, "MIN_POSTS", 1)
    monkeypatch.setattr(analysis, "MIN_AUTHORS", 1)
    with closing(sample.connect(path)) as db:
        db.execute("DELETE FROM follows WHERE did=?", (did("reply-0"),))
        db.execute("UPDATE follows SET status='too_many' WHERE did=?", (did("quote-1"),))
        db.execute("UPDATE follows SET status='unavailable' WHERE did=?", (did("repost-2"),))
        db.commit()
        with pytest.raises(ValueError, match="pending"):
            analysis._prepare(db, IP, LATE, tmp_path, pilot=False, incomplete=False)
        with pytest.raises(ValueError, match="23 December"):
            analysis._check(db, LATE - 1, pilot=False, incomplete=True)
        result, *_ = analysis._prepare(db, IP, LATE, tmp_path, pilot=False, incomplete=True)
        assert result["counts"]["pending_accounts"] == 1
        assert result["counts"]["posts_dropped_for_pending_accounts"] == 1
        assert result["estimates"]["quote_minus_repost"]["posts"] == 37


def test_all_commands_reject_data_root_inside_project(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("WTAD_DATA_ROOT", str(tmp_path / "private"))
    monkeypatch.setattr(cli, "PROJECT_ROOT", tmp_path)
    for name, flags in (("live-harvest", []), ("live-follows", []),
                        ("live-support", ["--topic", IP]), ("live-analysis", ["--topic", IP])):
        with pytest.raises(SystemExit) as error:
            cli.main([name, *flags])
        assert error.value.code == 1
        assert "outside the repository" in capsys.readouterr().err
