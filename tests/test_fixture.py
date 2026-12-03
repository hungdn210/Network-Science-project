import gzip
import json
import tarfile

from tests.fixture.generate import A1, B1, B2, FIRST_MINUTE, LAST_MINUTE, OTHER, OUTSIDE_WINDOW, write_fixture
from wtad.config import load_pass1


def test_fixture_rebuilds_byte_for_byte(fixture_files, tmp_path):
    second = write_fixture(tmp_path / "second")
    assert [file.read_bytes() for file in fixture_files] == [file.read_bytes() for file in second]


def test_user_posts_archive_has_one_jsonl_per_user_with_twenty_fields(fixture_files):
    expected = {
        "post_id": (int,), "user_id": (int,), "instance": (str,), "date": (int,), "text": (str,),
        "langs": (list, type(None)), "like_count": (int,), "reply_count": (int,), "repost_count": (int,),
        "reply_to": (int, type(None)), "replied_author": (int, type(None)),
        "thread_root": (int, type(None)), "thread_root_author": (int, type(None)),
        "repost_from": (int, type(None)), "reposted_author": (int, type(None)),
        "quotes": (int, type(None)), "quoted_author": (int, type(None)),
        "labels": (list, type(None)), "sent_label": (int, type(None)), "sent_score": (float, type(None)),
    }
    archive, _ = fixture_files
    with tarfile.open(archive) as tar:
        root, *members = tar.getmembers()
        assert root.name == "user_posts" and root.isdir()
        assert [member.name for member in members] == [f"user_posts/{user}.jsonl" for user in range(OTHER + 1)]
        for user, member in enumerate(members):
            assert member.isfile()
            records = list(tar.extractfile(member))
            assert records
            for line in records:
                row = json.loads(line)
                assert row.keys() == expected.keys()
                assert all(type(row[key]) in allowed for key, allowed in expected.items())
                assert row["user_id"] == user
                assert line.endswith(b"\n")
                assert len(str(row["date"])) == 12
                for key in ("langs", "labels"):
                    if row[key] is not None:
                        assert all(type(item) is str for item in row[key])


def test_interactions_csv_has_no_header_and_retains_inherited_fields(fixture_files, rows):
    _, interactions = fixture_files
    with gzip.open(interactions, "rt", encoding="ascii") as stream:
        lines = [line.rstrip("\n") for line in stream]
    assert len(lines) == sum(any(row[key] is not None and row[key] != 0 for key in (
        "replied_author", "thread_root_author", "reposted_author", "quoted_author",
    )) for row in rows.values())
    assert all(len(line.split(",")) == 6 and all(
        field == "None" or field.isdecimal() for field in line.split(",")
    ) for line in lines)
    dual = rows["repost_of_dual"]
    assert f"{A1},{B2},{B2},{B1},{dual['quoted_author']},{dual['date']}" in lines
    assert f"{A1},None,None,{B1},None,{FIRST_MINUTE}" in lines


def test_publisher_csv_omits_rows_with_only_zero_target_author(fixture_files, rows):
    _, interactions = fixture_files
    row = rows["zero_author_reply"]
    assert row["replied_author"] == row["thread_root_author"] == 0
    with gzip.open(interactions, "rt", encoding="ascii") as stream:
        assert f"{B2},0,0,None,None,{row['date']}\n" not in stream.readlines()


def test_first_minute_of_archive_window_is_represented(rows):
    start = load_pass1().window_start
    assert rows["first_minute"]["date"] == FIRST_MINUTE == int(start.strftime("%Y%m%d0000"))


def test_last_minute_of_archive_window_is_represented(rows):
    end = load_pass1().window_end
    assert rows["last_minute"]["date"] == LAST_MINUTE == int(end.strftime("%Y%m%d2359"))


def test_post_outside_archive_window_is_represented(rows):
    assert rows["outside_window"]["date"] == OUTSIDE_WINDOW > LAST_MINUTE


def test_non_english_post_is_represented(rows):
    assert rows["non_english"]["langs"] == ["jpn"]
    assert rows["non_english"]["text"] == "\u3053\u3093\u306b\u3061\u306f"


def test_null_language_is_a_json_null(rows):
    assert rows["null_lang"]["langs"] is None
