"""Download complete public follow lists for the frozen live-sample accounts."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from itertools import batched
import json
from math import isfinite
from threading import Lock
from time import monotonic, sleep, time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import zlib

from ..config import PROJECT_ROOT
from ..pass1_state import run_lock
from .sample import TOPICS, account_info, connect, micros, needed_accounts, needed_posts, now_us, private_directory

API = "https://public.api.bsky.app/xrpc/"
USER_AGENT = "wtad-student-project/1.0"
FOLLOW_START = datetime(2026, 12, 13, tzinfo=UTC)
MAX_FOLLOWS = 50_000


class _Unavailable(Exception):
    """The API does not serve this account, for example because it was deactivated."""


def _http(method, params):
    request = Request(API + method + "?" + urlencode(params), headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def _retry_after(headers, now):
    delays = [0.]
    for name in ("Retry-After", "ratelimit-reset"):
        value = headers.get(name) if headers is not None else None
        if value:
            try:
                seconds = float(value)
                if isfinite(seconds):
                    delays.append(seconds - now if name == "ratelimit-reset" else seconds)
            except ValueError:
                try:
                    delays.append(parsedate_to_datetime(value).timestamp() - now)
                except (ValueError, TypeError, OverflowError):
                    pass
    return max(delays)


class _Client:
    def __init__(self, http, clock, wall, pause):
        self.http, self.clock, self.wall, self.pause = http, clock, wall, pause
        self.lock = Lock()
        self.next_token = self.blocked_until = float("-inf")
        self.failures = 0
        self.stopped = False

    def _acquire(self):
        # A one-token bucket prevents the four threads from bursting above eight requests per second.
        while True:
            with self.lock:
                if self.stopped:
                    raise RuntimeError("Follow download stopped after 20 consecutive request failures.")
                now = self.clock()
                delay = max(self.next_token, self.blocked_until) - now
                if delay <= 0:
                    self.next_token = now + 1 / 8
                    return
            self.pause(delay)

    def get(self, method, params, parse):
        delay = 1
        while True:
            self._acquire()
            retry_after = 0.
            try:
                result = parse(self.http(method, params))
            except HTTPError as error:
                if error.code in (400, 404):
                    error.close()
                    with self.lock:
                        # A long run of refusals means a broken request, so it must stop the download.
                        self.failures += 1
                        self.stopped |= self.failures >= 20
                    raise _Unavailable(f"Public follow API returned HTTP {error.code}.") from None
                if error.code != 429 and not 500 <= error.code < 600:
                    error.close()
                    raise RuntimeError(f"Public follow API returned HTTP {error.code}.") from None
                retry_after = _retry_after(error.headers, self.wall())
                error.close()
            except (URLError, OSError, HTTPException, ValueError, TypeError, KeyError):
                pass
            else:
                with self.lock:
                    self.failures = 0
                return result
            with self.lock:
                self.failures += 1
                self.stopped |= self.failures >= 20
                self.blocked_until = max(self.blocked_until, self.clock() + max(delay, retry_after))
            delay = min(60, 2 * delay)


def _profiles(body):
    profiles = {row["did"]: row["followsCount"] for row in body["profiles"]}
    if any(type(count) is not int or count < 0 for count in profiles.values()):
        raise ValueError
    return profiles


def _page(body):
    dids = [row["did"] for row in body["follows"]]
    cursor = body.get("cursor")
    if (any(not isinstance(did, str) or not did.startswith("did:") for did in dids)
            or cursor is not None and not isinstance(cursor, str)):
        raise ValueError
    return dids, cursor


def _follow_list(client, did):
    params = [("actor", did), ("limit", 100)]
    dids, seen = set(), set()
    cursor = None
    while True:
        page, cursor = client.get("app.bsky.graph.getFollows", params + ([("cursor", cursor)] if cursor else []), _page)
        dids.update(page)
        if not cursor:
            break
        if cursor in seen:
            raise RuntimeError("Public follow API repeated a pagination cursor.")
        seen.add(cursor)
    dids.discard(did)
    return len(dids), zlib.compress(json.dumps(sorted(dids), separators=(",", ":")).encode())


def _progress(finished, total, started, clock):
    remaining = (clock() - started) * (total - finished) / finished if finished else 0
    print(f"Accounts finished: {finished}/{total}. Estimated time left: {remaining:.0f} seconds.", flush=True)


def download(db, topic, *, limit=None, now=now_us, http=_http, clock=monotonic, wall=time, pause=sleep):
    current = now()
    if current < micros(FOLLOW_START):
        raise ValueError("Follow collection starts on 13 December 2026 UTC.")
    accounts = needed_accounts(needed_posts(db, topic, current))
    saved = account_info(db, accounts)
    pending = sorted(did for did in accounts if saved.get(did, ("pending",))[0] == "pending")[:limit]
    client = _Client(http, clock, wall, pause)
    started = clock()
    finished = 0
    profiled = {did: saved[did][1] for did in pending if did in saved and saved[did][1] is not None}
    for batch in batched((did for did in pending if did not in profiled), 25):
        try:
            profiles = client.get("app.bsky.actor.getProfiles", [("actors", did) for did in batch], _profiles)
        except _Unavailable as error:
            raise RuntimeError(str(error)) from None
        rows = []
        for did in batch:
            count = profiles.get(did)
            status = "pending" if count is not None and count <= MAX_FOLLOWS else (
                "unavailable" if count is None else "too_many")
            rows.append((did, status, now(), count))
            if status == "pending":
                profiled[did] = count
            else:
                finished += 1
        with db:
            db.executemany("INSERT OR REPLACE INTO follows(did, status, time_us, follow_count) VALUES (?, ?, ?, ?)",
                           rows)
    print(f"Accounts selected: {len(pending)}. Follow lists to download: {len(profiled)}.", flush=True)
    last_progress = clock()
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {pool.submit(_follow_list, client, did): did for did in profiled}
        try:
            for job in as_completed(jobs):
                try:
                    (count, data), status = job.result(), "complete"
                except _Unavailable:
                    count, data, status = None, None, "unavailable"
                with db:
                    db.execute("UPDATE follows SET status=?, time_us=?, follows=?, list_count=? WHERE did=?",
                               (status, now(), data, count, jobs[job]))
                finished += 1
                if clock() - last_progress >= 5:
                    _progress(finished, len(pending), started, clock)
                    last_progress = clock()
        finally:
            for job in jobs:
                job.cancel()
    _progress(finished, len(pending), started, clock)
    return finished


def run(topic=TOPICS[0], *, limit=None, project=PROJECT_ROOT):
    if limit is not None and limit < 0:
        raise ValueError("The account limit must be nonnegative.")
    directory = private_directory(project)
    with run_lock(directory / "follows"), closing(connect(directory / "sample.sqlite")) as db:
        return download(db, topic, limit=limit)
