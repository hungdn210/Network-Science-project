import pytest

from tests.fixture.generate import A1, A2, B1, B2, UNCRAWLED, WORKED_REPOSTS
from wtad.records import Action, classify, classify_repeated_post_id, exclude_self_edges, is_authored


def test_plain_authored_post_has_no_actions(rows):
    post = rows["first_minute"]
    assert is_authored(post)
    assert classify(post) == ()


def test_authored_reply_uses_immediate_parent_and_action_time(rows):
    post = rows["resolved_reply"]
    assert post["thread_root_author"] == B2
    assert classify(post) == (Action(A2, B1, rows["reply"]["post_id"], "reply", post["date"],
                                     "action", frozenset()),)


def test_authored_quote_targets_the_quoted_post(rows):
    post = rows["quote"]
    assert classify(post) == (Action(B1, B2, rows["b2_plain"]["post_id"], "quote", post["date"],
                                     "action", frozenset()),)


def test_authored_dual_action_emits_one_reply_and_one_quote(rows):
    post = rows["dual"]
    assert is_authored(post)
    flags = frozenset({"dual_action"})
    assert classify(post) == (
        Action(B1, B2, post["reply_to"], "reply", post["date"], "action", flags),
        Action(B1, A2, post["quotes"], "quote", post["date"], "action", flags),
    )


def test_repost_of_plain_post_uses_source_time_and_accepts_zero_ids(rows):
    post = rows["worked_cross_1"]
    source = rows["first_minute"]
    assert post["post_id"] != source["post_id"]
    assert classify(post) == (Action(0, B1, 0, "repost", source["date"], "source_post", frozenset()),)


@pytest.mark.parametrize(("name", "source_name", "inherited"), [
    pytest.param("repost_of_reply", "reply", {"inherited_reply"}, id="repost_of_reply"),
    pytest.param("repost_of_quote", "quote", {"inherited_quote"}, id="repost_of_quote"),
    pytest.param("repost_of_dual", "dual", {"inherited_reply", "inherited_quote"}, id="repost_of_dual_action"),
])
def test_repost_classification_preserves_inheritance_without_extra_actions(rows, name, source_name, inherited):
    post, source = rows[name], rows[source_name]
    for field in ("reply_to", "replied_author", "thread_root", "thread_root_author", "quotes", "quoted_author"):
        assert post[field] == source[field]
    assert classify(post) == (Action(A1, B1, source["post_id"], "repost", source["date"],
                                     "source_post", frozenset(inherited)),)


@pytest.mark.parametrize(("name", "layer"), [
    ("self_reply", "reply"), ("self_quote", "quote"), ("self_repost", "repost"),
])
def test_self_edges_are_flagged_then_excluded(rows, name, layer):
    action, = classify(rows[name])
    other, = classify(rows["quote"])
    assert action.layer == layer
    assert action.actor == action.target_author == A2
    assert action.flags == {"self_edge"}
    assert list(exclude_self_edges((action, other))) == [other]


def test_exact_duplicate_row_is_detected(rows):
    assert classify_repeated_post_id(rows["resolved_reply"], rows["exact_duplicate"]) == "exact_duplicate"


def test_same_post_id_with_different_content_is_detected_as_a_collision(rows):
    assert classify_repeated_post_id(rows["resolved_reply"], rows["post_id_collision"]) == "collision"
    with pytest.raises(ValueError, match="same valid post_id"):
        classify_repeated_post_id(rows["resolved_reply"], rows["quote"])


def test_unresolved_reply_to_uncrawled_author_keeps_target_reference(rows):
    action, = classify(rows["unresolved_reply"])
    assert action.target_author == UNCRAWLED
    assert action.target_author not in {row["user_id"] for row in rows.values()}
    assert action.target_post_id not in {row["post_id"] for row in rows.values()}


def test_resolved_reply_to_crawled_author_matches_target_post_and_author(rows):
    action, = classify(rows["resolved_reply"])
    targets = {(row["post_id"], row["user_id"]) for row in rows.values() if is_authored(row)}
    assert (action.target_post_id, action.target_author) in targets
    assert action.target_author == B1


def test_repost_text_is_copied_and_ineligible_as_reposter_words(rows):
    for name in (*WORKED_REPOSTS, "repost_of_reply", "repost_of_quote", "repost_of_dual", "self_repost"):
        post = rows[name]
        assert not is_authored(post)
        source = next(row for row in rows.values() if row["post_id"] == post["repost_from"])
        assert post["text"] == source["text"]
        assert is_authored(source)
    assert is_authored(rows["quote"])


def test_zero_target_author_is_valid(rows):
    action, = classify(rows["zero_author_reply"])
    assert action.target_author == 0
    assert action.flags == set()


def test_missing_repost_fields_keep_one_candidate_and_block_authored_text():
    row = {"reposted_author": 0, "reply_to": 0, "quoted_author": None}
    assert not is_authored(row)
    assert classify(row) == (Action(None, 0, None, "repost", None, "source_post", frozenset({
        "inherited_reply", "missing_actor", "missing_target_post_id", "missing_time",
    })),)


def test_missing_fields_and_explicit_nulls_are_handled_for_authored_rows():
    assert is_authored({})
    assert classify({"reply_to": None, "quoted_author": None}) == ()
    action, = classify({"user_id": 0, "reply_to": 0, "date": None})
    assert action.flags == {"missing_target_author", "missing_time"}


def test_invalid_ids_and_time_are_flagged_instead_of_coerced():
    action, = classify({"user_id": True, "quotes": -1, "quoted_author": "0", "date": "unknown"})
    assert (action.actor, action.target_author, action.target_post_id, action.time) == (None,) * 4
    assert action.flags == {"invalid_actor", "invalid_target_author", "invalid_target_post_id", "invalid_time"}
