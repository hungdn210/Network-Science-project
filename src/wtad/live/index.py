"""Compact follow arrays for the live sample and its fixed-degree null."""

from contextlib import closing
import json
import sqlite3
import zlib

import numpy as np

from ..follow_null import _Network


class LiveIndex:
    """The in-degrees and top-followee ranks use only followers we downloaded."""

    def __init__(self, users, offsets, links, ids):
        self.users, self.offsets, self.links = users, offsets, links
        degree_type = np.uint16 if len(users) <= np.iinfo(np.uint16).max else np.uint32
        degrees = np.zeros(ids, dtype=degree_type)
        for i in range(len(users)):
            degrees[self.outgoing(i)] += 1
        self.targets = np.flatnonzero(degrees).astype(np.int32)
        self.in_degrees = degrees[self.targets]
        self.top = _top_targets(self.in_degrees)
        self.trimmed_degrees = np.empty(len(users), dtype=np.int32)
        excluded = np.zeros(ids, dtype=bool)
        excluded[self.targets] = self.top
        for i in range(len(users)):
            row = self.outgoing(i)
            self.trimmed_degrees[i] = len(row) - np.count_nonzero(excluded[row])

    def outgoing(self, position):
        return self.links[self.offsets[position]:self.offsets[position + 1]]

    def null_network(self):
        columns = np.empty_like(self.links)
        for i in range(len(self.users)):
            columns[self.offsets[i]:self.offsets[i + 1]] = self.targets.searchsorted(self.outgoing(i))
        own = self.targets.searchsorted(self.users)
        present = own < len(self.targets)
        present[present] = self.targets[own[present]] == self.users[present]
        own[~present] = -1
        return _Network(columns, self.offsets, own.astype(np.int32), self.in_degrees)


def _top_targets(degrees):
    if not len(degrees):
        return np.empty(0, dtype=bool)
    n = (len(degrees) + 99) // 100
    limit = np.partition(degrees, len(degrees) - n)[-n]
    top = degrees > limit
    left = n - np.count_nonzero(top)
    for start in range(0, len(degrees), 1_000_000):
        ties = np.flatnonzero(degrees[start:start + 1_000_000] == limit)
        top[start + ties[:left]] = True
        left -= min(len(ties), left)
        if not left:
            break
    return top


def _lists(db, accounts):
    rows = db.execute("""
        SELECT did, follows, list_count FROM follows
        WHERE did IN (SELECT value FROM json_each(?)) AND status='complete' ORDER BY did
    """, (json.dumps(sorted(accounts)),))
    for did, blob, size in rows:
        following = set(json.loads(zlib.decompress(blob))) - {did}
        if len(following) != size:
            raise ValueError("A stored follow list differs from its recorded size.")
        yield did, following


def build_index(db, info, accounts, scratch):
    complete = {did for did in accounts if did in info and info[did][0] == "complete"}
    size = sum(info[did][2] for did in complete)
    links = np.empty(size, dtype=np.int32)
    with closing(sqlite3.connect(scratch / "ids.sqlite")) as mapping:
        mapping.executescript("""
            PRAGMA journal_mode=OFF;
            PRAGMA synchronous=OFF;
            PRAGMA temp_store=MEMORY;
            CREATE TABLE dids (did TEXT PRIMARY KEY) WITHOUT ROWID;
        """)
        mapping.executemany("INSERT INTO dids VALUES (?)", ((did,) for did in accounts))
        for _, following in _lists(db, complete):
            mapping.executemany("INSERT OR IGNORE INTO dids VALUES (?)", ((did,) for did in sorted(following)))
        mapping.executescript("""
            CREATE TABLE numbers (id INTEGER PRIMARY KEY, did TEXT UNIQUE);
            INSERT INTO numbers(did) SELECT did FROM dids ORDER BY did;
            DROP TABLE dids;
        """)
        ids = mapping.execute("SELECT count(*) FROM numbers").fetchone()[0] + 1
        numbers = dict(mapping.execute("SELECT n.did, n.id FROM json_each(?) j JOIN numbers n ON n.did = j.value",
                                       (json.dumps(sorted(accounts)),)))
        users, offsets = [], [0]
        for did, following in _lists(db, complete):
            users.append(numbers[did])
            offsets.append(offsets[-1] + len(following))
            rows = mapping.execute("""
                SELECT n.id FROM json_each(?) j JOIN numbers n ON n.did = j.value ORDER BY n.id
            """, (json.dumps(sorted(following)),))
            links[offsets[-2]:offsets[-1]] = np.fromiter((row[0] for row in rows), np.int32, len(following))
    return LiveIndex(np.asarray(users, dtype=np.int32), np.asarray(offsets, dtype=np.int64), links, ids), numbers
