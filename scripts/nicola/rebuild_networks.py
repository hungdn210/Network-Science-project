# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "orjson", "duckdb", "pyarrow"]
# ///
"""Rebuild the account sample, its reaction links and its follow links from the raw archive.

Run:  uv run rebuild_networks.py BLUESKY_FOLDER REPO_FOLDER

Follows analysis_plan.md sections 2 and 13.2:
  * a row with repost_from is a repost only (it inherits the reply and quote fields
    of the original, which must not be counted again)
  * target = English authored post with a strict dictionary term, same author as the
    reference, inside the archive window, no self-reactions
  * leave out the reserved 30% of topic posts and exact text copies, as target and as
    the reacting reply or quote
  * cohort = accounts present in all three layers
Not repeated: the pipeline's rejection of colliding post numbers.

Writes to private/ (raw account numbers, keep off GitHub):
  reactions_<topic>.csv  layer, source, target, count
  follows_<topic>.csv    follower, followee (both in the cohort)
  by_post_<topic>.csv    post, author, layer, reactor (distinct, both in the cohort)
  dated_<topic>.csv      post, author, posted, layer, reactor, reacted (all accounts, first reaction;
                         for a repost the archive only has the date of the original post)
"""
import sys
import tarfile
import time
import unicodedata
from hashlib import sha1
from multiprocessing import Pool
from pathlib import Path

import duckdb
import numpy as np
import orjson

RAW, REPO = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(REPO / "src"))
from wtad.pass2_text import TOPICS, Dictionaries, mask  # noqa: E402

TAR = RAW / "user_posts.tar"
OUT = Path(__file__).resolve().parent / "private"
START, END = 202302170000, 202403182359
STUDY = Dictionaries(REPO / "config/dictionaries_v0.toml", REPO / "config/superset_terms.toml")
BITS = [mask(topic, "strict") for topic in TOPICS]
EXPECTED = {"israel_palestine": (7222, 37307, 116146, 18596), "russia_ukraine": (2557, 7483, 19564, 4089)}
LAYERS = ("reply", "repost", "quote")
targets = None


def text_hash(text):
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    return int.from_bytes(sha1(text.encode("utf-8", "surrogatepass")).digest()[:8], "little", signed=True)


def rows(members):
    with open(TAR, "rb") as handle:
        for offset, size in members:
            handle.seek(offset)
            for line in handle.read(size).split(b"\n"):
                if line.strip():
                    try:
                        yield orjson.loads(line)
                    except orjson.JSONDecodeError:
                        pass


def topic_posts(members):
    found = []
    for d in rows(members):
        text, langs = d.get("text"), d.get("langs") or ()
        if d.get("repost_from") is not None or not text or not text.strip():
            continue
        if "eng" not in ([langs] if isinstance(langs, str) else langs):
            continue
        flags = 0
        for term in STUDY.study_hits(text):
            flags |= STUDY.study_masks[term]
        topics = sum(1 << i for i, bit in enumerate(BITS) if flags & bit)
        if topics:
            found.append((d["post_id"], d["user_id"], d["date"] or 0, topics, text_hash(text)))
    return np.array(found, dtype=np.int64).reshape(-1, 5)


def load_targets(path):
    global targets
    targets = np.load(path)


def reactions(members):
    """actor, layer, target post, target author, date, own post, own text hash"""
    found, known = [], set(targets.tolist())
    for d in rows(members):
        if d.get("repost_from") is not None:
            links = ((1, d["repost_from"], d.get("reposted_author")),)
        else:
            links = ((0, d.get("reply_to"), d.get("replied_author")), (2, d.get("quotes"), d.get("quoted_author")))
        for layer, post, author in links:
            if post in known and author is not None and author != d["user_id"]:
                found.append((d["user_id"], layer, post, author, d["date"] or 0, d["post_id"],
                              0 if layer == 1 or not d.get("text") else text_hash(d["text"])))
    return np.array(found, dtype=np.int64).reshape(-1, 7)


def main():
    start = time.time()

    def log(*words):
        print(f"{time.time() - start:5.0f}s", *words, flush=True)
    OUT.mkdir(exist_ok=True)
    with tarfile.open(TAR, "r:") as archive:
        members = np.array([(m.offset_data, m.size) for m in archive if m.isfile()], dtype=np.int64)
    cuts = np.searchsorted(np.cumsum(members[:, 1]), np.linspace(0, members[:, 1].sum(), 601)[1:-1])
    jobs = [chunk.tolist() for chunk in np.split(members, cuts)]
    log(len(members), "user files")
    with Pool() as pool:
        posts = np.concatenate(list(pool.imap_unordered(topic_posts, jobs)))
    log(len(posts), "topic posts")
    np.save(OUT / "targets.npy", np.unique(posts[:, 0]))
    with Pool(initializer=load_targets, initargs=(OUT / "targets.npy",)) as pool:
        acts = np.concatenate(list(pool.imap_unordered(reactions, jobs)))
    (OUT / "targets.npy").unlink()
    log(len(acts), "reactions to them")

    db = duckdb.connect()
    for name, data, columns in (("posts", posts, "post author date topics hash"),
                                ("acts", acts, "actor layer post author date own hash")):
        columns = dict(zip(columns.split(), data.T))
        db.register("incoming", {k: np.ascontiguousarray(v) for k, v in columns.items()})
        db.execute(f"CREATE TABLE {name} AS SELECT DISTINCT * FROM incoming")
        db.unregister("incoming")
    db.execute(f"""
        CREATE TABLE reserved AS SELECT post, hash FROM posts
            WHERE md5_number_lower(concat('20261130:', post)) % 100 < 30;
        CREATE TABLE kept AS SELECT a.actor, a.layer, a.post, a.author, a.own, p.topics, p.date AS posted, a.date AS reacted
            FROM acts a JOIN posts p ON a.post = p.post AND a.author = p.author
            WHERE a.date BETWEEN {START} AND {END} AND p.date BETWEEN {START} AND {END}
              AND p.hash NOT IN (SELECT hash FROM reserved)
              AND (a.layer = 1 OR (a.hash NOT IN (SELECT hash FROM reserved)
                                   AND a.own NOT IN (SELECT post FROM reserved)));""")
    log("rules applied")
    for i, topic in enumerate(TOPICS):
        db.execute(f"""
            CREATE OR REPLACE TABLE r AS SELECT * FROM kept WHERE topics & {1 << i} <> 0;
            CREATE OR REPLACE TABLE cohort AS SELECT id FROM
                (SELECT actor AS id, layer FROM r UNION SELECT author, layer FROM r)
                GROUP BY id HAVING count(DISTINCT layer) = 3;
            CREATE OR REPLACE TABLE links AS SELECT layer, actor, author, count(*) AS n FROM r
                WHERE actor IN (FROM cohort) AND author IN (FROM cohort) GROUP BY ALL;
            CREATE OR REPLACE TABLE follows AS SELECT DISTINCT column0 AS follower, column1 AS followee
                FROM read_csv('{RAW / "followers.csv"}', header = false)
                WHERE column0 IN (FROM cohort) AND column1 IN (FROM cohort) AND column0 <> column1;""")
        events = dict(db.execute("SELECT layer, count(*) FROM r GROUP BY layer").fetchall())
        size = db.execute("SELECT count(*) FROM cohort").fetchone()[0]
        pairs = dict(db.execute("SELECT layer, count(*) FROM links GROUP BY layer").fetchall())
        log(topic, "reactions", [events[k] for k in range(3)], "| accounts", size, "links",
            [pairs[k] for k in range(3)], "| study", EXPECTED[topic],
            "| follow links", db.execute("SELECT count(*) FROM follows").fetchone()[0])
        db.execute(f"""COPY (SELECT ['reply', 'repost', 'quote'][layer + 1] AS layer, actor AS source,
                       author AS target, n AS count FROM links ORDER BY ALL) TO '{OUT / f"reactions_{topic}.csv"}';
                       COPY (FROM follows ORDER BY ALL) TO '{OUT / f"follows_{topic}.csv"}';
                       COPY (SELECT DISTINCT post, author, ['reply', 'repost', 'quote'][layer + 1] AS layer,
                             actor AS reactor FROM r WHERE actor IN (FROM cohort) AND author IN (FROM cohort)
                             ORDER BY ALL) TO '{OUT / f"by_post_{topic}.csv"}';
                       COPY (SELECT post, author, posted, ['reply', 'repost', 'quote'][layer + 1] AS layer,
                             actor AS reactor, min(reacted) AS reacted FROM r GROUP BY ALL
                             ORDER BY ALL) TO '{OUT / f"dated_{topic}.csv"}'""")


if __name__ == "__main__":
    main()
