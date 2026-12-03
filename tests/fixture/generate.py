"""Write deterministic synthetic files in the publisher's two release formats."""

from collections import defaultdict
import gzip
from io import BytesIO
import json
from pathlib import Path
import tarfile

A1, A2, B1, B2, OTHER = range(5)
UNCRAWLED = 9
FIRST_MINUTE = 202302170000
LAST_MINUTE = 202403182359
OUTSIDE_WINDOW = 202403190000
WORKED_REPOSTS = (
    "worked_cross_1", "worked_cross_2", "worked_cross_3", "worked_cross_4",
    "worked_a_within", "worked_b_within",
)
CSV_FIELDS = ("user_id", "replied_author", "thread_root_author", "reposted_author", "quoted_author", "date")


def _post(post_id, user_id, **fields):
    return {
        "post_id": post_id, "user_id": user_id, "instance": "example.invalid",
        "date": 202310071200, "text": "Synthetic text.", "langs": ["eng"],
        "like_count": 0, "reply_count": 0, "repost_count": 0,
        "reply_to": None, "replied_author": None, "thread_root": None, "thread_root_author": None,
        "repost_from": None, "reposted_author": None, "quotes": None, "quoted_author": None,
        "labels": None, "sent_label": None, "sent_score": None,
    } | fields


def _reply(parent, root=None):
    root = parent if root is None else root
    return {"reply_to": parent["post_id"], "replied_author": parent["user_id"],
            "thread_root": root["post_id"], "thread_root_author": root["user_id"]}


def _quote(target):
    return {"quotes": target["post_id"], "quoted_author": target["user_id"]}


def _repost(post_id, user_id, source):
    return source | {"post_id": post_id, "user_id": user_id,
                     "repost_from": source["post_id"], "reposted_author": source["user_id"]}


def fixture_rows():
    """Return named scenarios in insertion order, with archive-format dictionaries."""
    rows = {
        "first_minute": _post(0, B1, date=FIRST_MINUTE, text="First synthetic post."),
        "b1_plain_2": _post(1, B1),
        "b1_plain_3": _post(2, B1),
        "b1_plain_4": _post(3, B1),
        "last_minute": _post(4, A2, date=LAST_MINUTE),
        "b2_plain": _post(5, B2, labels=["synthetic"], sent_label=0, sent_score=0.5),
        "a1_plain": _post(6, A1),
        "outside_window": _post(7, OTHER, date=OUTSIDE_WINDOW),
        "non_english": _post(8, OTHER, langs=["jpn"], text="\u3053\u3093\u306b\u3061\u306f"),
        "null_lang": _post(9, OTHER, langs=None),
        "a2_plain": _post(18, A2),
    }
    b2 = rows["b2_plain"]
    a2 = rows["last_minute"]
    rows.update(
        reply=_post(10, B1, **_reply(b2)),
        quote=_post(11, B1, **_quote(b2)),
        dual=_post(12, B1, **_reply(b2), **_quote(rows["a2_plain"])),
        self_reply=_post(13, A2, **_reply(a2), date=LAST_MINUTE),
        self_quote=_post(14, A2, **_quote(a2), date=LAST_MINUTE),
        unresolved_reply=_post(15, A1, **_reply(_post(90, UNCRAWLED))),
        zero_author_reply=_post(16, B2, **_reply(rows["a1_plain"])),
    )
    rows["resolved_reply"] = _post(17, A2, **_reply(rows["reply"], root=b2))
    rows["exact_duplicate"] = rows["resolved_reply"].copy()
    rows["post_id_collision"] = rows["resolved_reply"] | {"text": "Synthetic collision."}
    sources = ("first_minute", "b1_plain_2", "b1_plain_3", "b1_plain_4", "last_minute", "b2_plain")
    for post_id, (name, actor, source) in enumerate(zip(WORKED_REPOSTS, (A1,) * 5 + (B1,), sources), start=20):
        rows[name] = _repost(post_id, actor, rows[source])
    rows.update(
        repost_of_reply=_repost(26, A1, rows["reply"]),
        repost_of_quote=_repost(27, A1, rows["quote"]),
        repost_of_dual=_repost(28, A1, rows["dual"]),
        self_repost=_repost(29, A2, a2),
    )
    return rows


def group_rows(rows):
    grouped = defaultdict(list)
    for name, row in rows.items():
        grouped[row["user_id"]].append((name, row))
    return dict(sorted(grouped.items()))


def write_fixture(directory: Path, rows=None, invalid_lines=None) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / "user_posts.tar.gz"
    interactions = directory / "interactions.csv.gz"
    grouped = group_rows(fixture_rows() if rows is None else rows)
    with archive.open("wb") as output, gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|") as tar:
            root = tarfile.TarInfo("user_posts")
            root.type = tarfile.DIRTYPE
            root.mode = 0o755
            tar.addfile(root)
            for user, records in grouped.items():
                lines = [(json.dumps(row, ensure_ascii=True) + "\n").encode("ascii") for _, row in records]
                if invalid_lines:
                    lines[1:1] = invalid_lines.get(user, ())
                payload = b"".join(lines)
                member = tarfile.TarInfo(f"user_posts/{user}.jsonl")
                member.size = len(payload)
                tar.addfile(member, BytesIO(payload))
    with interactions.open("wb") as output, gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as gz:
        for records in grouped.values():
            for _, row in records:
                fields = [row[name] for name in CSV_FIELDS]
                # The publisher's CSV skips rows whose four target-author fields are null or zero.
                if any(value is not None and value != 0 for value in fields[1:5]):
                    gz.write((",".join(map(str, fields)) + "\n").encode("ascii"))
    return archive, interactions
