"""Recognize the affirmative analysis-plan freeze line."""

from datetime import date
import re


def has_frozen_marker(contents: str) -> bool:
    legacy = {"FROZEN", "FROZEN.", "Status: FROZEN", "Status: FROZEN."}
    for line in contents.splitlines():
        marker = line.strip().lstrip("# ").replace("*", "").strip()
        if marker in legacy:
            return True
        if match := re.fullmatch(r"FROZEN (\d{4}-\d{2}-\d{2})", marker):
            try:
                date.fromisoformat(match[1])
            except ValueError:
                continue
            return True
    return False


def require_topic_decision(contents, topic=None):
    """Resolve the topic from Harry's dated blinded decision."""
    accepted = {}
    for line in contents.splitlines():
        match = re.fullmatch(r"G2 (PRIMARY|REPLICATION) (israel_palestine|russia_ukraine) (\d{4}-\d{2}-\d{2})",
                             line.strip())
        if match:
            role, name, when = match.groups()
            date.fromisoformat(when)
            if role in accepted:
                raise ValueError(f"Record exactly one G2 {role} topic")
            accepted[role] = name
    if "PRIMARY" not in accepted or (topic is not None and topic not in accepted.values()):
        raise RuntimeError("Record the dated blinded G2 topic decision in analysis_plan.md before running outcomes.")
    return topic or accepted["PRIMARY"]
