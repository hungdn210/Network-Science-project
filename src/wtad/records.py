"""Classify Failla v3 records without joining targets or removing candidates."""

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
import json
from typing import Literal

Layer = Literal["repost", "reply", "quote"]
TimeKind = Literal["source_post", "action"]
Row = Mapping[str, object]


@dataclass(frozen=True, slots=True)
class Action:
    actor: int | None
    target_author: int | None
    target_post_id: int | None
    layer: Layer
    time: int | None
    time_kind: TimeKind
    flags: frozenset[str]


def is_authored(row: Row) -> bool:
    """Identify rows eligible as the timeline owner's own words."""
    return row.get("repost_from") is None and row.get("reposted_author") is None


def _action(row: Row, layer: Layer, author_key: str, post_key: str, flags: set[str]) -> Action:
    fields = {
        "actor": row.get("user_id"),
        "target_author": row.get(author_key),
        "target_post_id": row.get(post_key),
        "time": row.get("date"),
    }
    flags = flags.copy()
    clean: dict[str, int | None] = {}
    for field, value in fields.items():
        if value is None:
            flags.add(f"missing_{field}")
        elif type(value) is int and value >= 0:
            clean[field] = value
            continue
        else:
            flags.add(f"invalid_{field}")
        clean[field] = None
    if clean["actor"] is not None and clean["actor"] == clean["target_author"]:
        flags.add("self_edge")
    return Action(
        actor=clean["actor"], target_author=clean["target_author"],
        target_post_id=clean["target_post_id"], layer=layer, time=clean["time"],
        time_kind="source_post" if layer == "repost" else "action",
        flags=frozenset(flags),
    )


def classify(row: Row) -> tuple[Action, ...]:
    """Emit one candidate per action, flagging incomplete values for later filtering."""
    repost = not is_authored(row)
    reply = row.get("reply_to") is not None or row.get("replied_author") is not None
    quote = row.get("quotes") is not None or row.get("quoted_author") is not None
    flags: set[str] = set()
    if repost:
        if reply:
            flags.add("inherited_reply")
        if quote:
            flags.add("inherited_quote")
        return (_action(row, "repost", "reposted_author", "repost_from", flags),)

    actions = []
    if reply and quote:
        flags.add("dual_action")
    if reply:
        actions.append(_action(row, "reply", "replied_author", "reply_to", flags))
    if quote:
        actions.append(_action(row, "quote", "quoted_author", "quotes", flags))
    return tuple(actions)


def exclude_self_edges(actions: Iterable[Action]) -> Iterator[Action]:
    """Remove candidates the classifier marked as self-edges."""
    return (action for action in actions if "self_edge" not in action.flags)


def canonical_row_json(row: Row) -> bytes:
    """Serialize all released fields for exact row comparison, ignoring object key order."""
    return json.dumps(dict(row), sort_keys=True, separators=(",", ":")).encode()


def classify_repeated_post_id(first: Row, repeated: Row) -> Literal["exact_duplicate", "collision"]:
    """Compare two rows for an ID that a caller has grouped, without discarding either."""
    post_id = first.get("post_id")
    other_id = repeated.get("post_id")
    if type(post_id) is not int or post_id < 0 or type(other_id) is not int or post_id != other_id:
        raise ValueError("Both rows must have the same valid post_id")
    if canonical_row_json(first) == canonical_row_json(repeated):
        return "exact_duplicate"
    return "collision"
