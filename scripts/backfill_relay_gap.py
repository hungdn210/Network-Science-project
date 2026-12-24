"""Fill a recorded Jetstream gap from the Bluesky relay firehose (one-off).

Phase A (gap_start .. gap_end): every post and repost event goes through the same
`_event` logic as live-harvest, so topic posts and reactions are kept exactly as the
harvest would have kept them.
Phase B (gap_end .. harvest cursor): only reactions whose target is a post recovered
in phase A are added (the Jetstream harvest dropped those because their target was
unknown), and deletes are applied.

The relay keeps about 72 hours, so this must run while the gap is still on the relay.
Run:  uv run --locked --with websockets==15.0.1 --with libipld python scripts/backfill_relay_gap.py SEQ
where SEQ is a relay sequence number shortly before the gap start.

Fixed on 22 December 2026, after both runs: the set of recovered posts is now built before the
first commit after the gap is handled. Before, a reaction in that first commit, and in the first
commit of a resumed run, raised an error and was counted as malformed (once in each run).
"""

import asyncio
from contextlib import closing
from datetime import datetime
import json
import sys
import time

from wtad.config import PROJECT_ROOT, SUPERSET_TERMS_FILE
from wtad.pass1_state import run_lock
from wtad.pass2_text import Dictionaries
from wtad.live.harvest import _create, _event, _targets
from wtad.live.sample import MICROSECOND, POST, REPOST, connect, private_directory, window

RELAY = "wss://bsky.network/xrpc/com.atproto.sync.subscribeRepos"
KEEP = (POST + "/", REPOST + "/")


def _micros(stamp):
    return int(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() * MICROSECOND)


def recovered_posts(db, gap_start, gap_end):
    db.commit()
    return {r[0] for r in db.execute("SELECT uri FROM posts WHERE time_us BETWEEN ? AND ?", (gap_start, gap_end))}


def handle_commit(db, body, state, gap, dictionaries, start, stop, decode_car):
    """Apply one relay commit. Phase A before gap end, phase B (deletes and reactions to recovered posts) after."""
    gap_start, gap_end = gap
    t = _micros(body["time"])
    if t < gap_start:
        return t
    if t > gap_end and state["recovered"] is None:
        state["recovered"] = recovered_posts(db, gap_start, gap_end)
        print(f"Phase A done: {len(state['recovered'])} posts in the gap", flush=True)
    actor = body["repo"]
    ops = [o for o in body["ops"] if o["path"].startswith(KEEP) and o["action"] in ("create", "delete")]
    if not ops:
        return t
    blocks = decode_car(body["blocks"])[1] if any(o["action"] == "create" for o in ops) else {}
    for op in ops:
        collection, key = op["path"].split("/", 1)
        record = blocks.get(op["cid"]) if op["action"] == "create" and op["cid"] is not None else None
        if op["action"] == "create" and record is None:
            continue
        event = {"kind": "commit", "did": actor,
                 "commit": {"collection": collection, "operation": op["action"], "rkey": key, "record": record}}
        try:
            if t <= gap_end:
                _event(db, event, t, dictionaries, start, stop)
                state["counts"]["a_events"] += 1
            elif op["action"] == "delete":
                _event(db, event, t, dictionaries, start, stop)
            elif any(target in state["recovered"] for _, target in _targets(collection, record)):
                # start == stop: no new posts, only reactions to known posts.
                _create(db, t, actor, collection, key, record, dictionaries, start, start)
                state["counts"]["b_reactions"] += 1
        except (KeyError, TypeError, ValueError, AttributeError):
            state["counts"]["malformed"] += 1
    return t


def main(start_seq):
    import libipld
    from websockets.asyncio.client import connect as websocket
    from websockets.exceptions import WebSocketException

    directory = private_directory(PROJECT_ROOT)
    dictionaries = Dictionaries(PROJECT_ROOT / "config/dictionaries_v0.toml", PROJECT_ROOT / SUPERSET_TERMS_FILE)
    with run_lock(directory / "harvest"), closing(connect(directory / "sample.sqlite")) as db:
        (gap_start, gap_end), = db.execute("SELECT requested, first_event FROM gaps").fetchall()
        cursor, = db.execute("SELECT cursor FROM harvest").fetchone()
        start, stop = window()
        state = {"seq": start_seq, "recovered": None, "counts": {"a_events": 0, "b_reactions": 0, "malformed": 0}}
        before = {r[0]: r[1] for r in db.execute("SELECT layer, count(*) FROM reactions GROUP BY layer")}
        posts_before = db.execute("SELECT count(*) FROM posts").fetchone()[0]

        async def run():
            last_print = time.time()
            while True:
                try:
                    async with websocket(f"{RELAY}?cursor={state['seq']}", max_size=None, ping_interval=None) as ws:
                        async for raw in ws:
                            header, body = libipld.decode_dag_cbor_multi(raw)
                            if header.get("t") != "#commit":
                                if "seq" in body:
                                    state["seq"] = body["seq"]
                                continue
                            t = handle_commit(db, body, state, (gap_start, gap_end), dictionaries, start, stop,
                                              libipld.decode_car)
                            state["seq"] = body["seq"]
                            if time.time() - last_print > 60:
                                db.commit()
                                print(f"{body['time']} seq={state['seq']} {state['counts']}", flush=True)
                                last_print = time.time()
                            if t >= cursor:
                                db.commit()
                                return
                except (OSError, TimeoutError, WebSocketException) as error:
                    db.commit()
                    print(f"Reconnecting after {type(error).__name__} from seq {state['seq']}", flush=True)
                    await asyncio.sleep(5)

        asyncio.run(run())
        # Waiting reactions added here belong to the past; drop them so they never match.
        db.execute("DELETE FROM waiting_reactions WHERE time_us <= ?", (gap_end + 600 * MICROSECOND,))
        db.execute("INSERT OR REPLACE INTO metadata VALUES ('gap_backfill', ?)", (json.dumps({
            "gap": [gap_start, gap_end], "source": RELAY, "phase_b_until": cursor,
            "run_at": datetime.now().isoformat(timespec="seconds"), **state["counts"]}),))
        db.commit()
        after = {r[0]: r[1] for r in db.execute("SELECT layer, count(*) FROM reactions GROUP BY layer")}
        print(json.dumps({"posts_added": db.execute("SELECT count(*) FROM posts").fetchone()[0] - posts_before,
                          "reactions_added": {k: after[k] - before.get(k, 0) for k in after},
                          **state["counts"]}, indent=2), flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]))
