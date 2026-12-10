"""Recognize the affirmative analysis-plan freeze line."""

from datetime import date
import re

G2_TOPICS = ("israel_palestine", "russia_ukraine")


def decision_lines(receipts, when):
    """Apply the frozen rule to the two completed blinded gate verdicts."""
    day = date.fromisoformat(when).isoformat()
    passing = []
    for topic in G2_TOPICS:
        receipt = receipts[topic]
        if (receipt["topic"] != topic or receipt["threshold_status"] != "frozen"
                or type(receipt["qualifies"]) is not bool):
            raise ValueError(f"Run G2 for {topic} with the frozen threshold rules.")
        if receipt["qualifies"]:
            passing.append(topic)
    if not passing:
        return [f"G2 FOLLOW_ONLY {G2_TOPICS[0]} {day}"]
    return [f"G2 {role} {topic} {day}" for role, topic in zip(("PRIMARY", "REPLICATION"), passing)]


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


def require_g2_freeze(plan, threshold_status):
    if threshold_status != "frozen" or not has_frozen_marker(plan.read_text(encoding="utf-8-sig")):
        raise ValueError("Freeze the analysis plan and G2 decision rules before issuing a verdict")


def require_topic_decision(contents, topic=None):
    """Resolve the topic from Harry's dated blinded decision."""
    if follow_only_topic(contents) is not None:
        raise RuntimeError("The frozen decision selected follow-only. Run core for the follow-only estimands.")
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


def follow_only_topic(contents, topic=None):
    """Read the dated fallback decision, if recorded."""
    decisions = []
    stance = False
    for line in contents.splitlines():
        line = line.strip()
        stance |= bool(re.fullmatch(r"G2 (PRIMARY|REPLICATION) (israel_palestine|russia_ukraine) \d{4}-\d{2}-\d{2}",
                                    line))
        if match := re.fullmatch(r"G2 FOLLOW_ONLY (israel_palestine|russia_ukraine) (\d{4}-\d{2}-\d{2})", line):
            name, when = match.groups()
            date.fromisoformat(when)
            decisions.append(name)
    if not decisions:
        return None
    if len(decisions) != 1 or stance:
        raise ValueError("A G2 follow-only decision must be unique and cannot coexist with a G2 stance decision.")
    if topic is not None and topic != decisions[0]:
        raise ValueError("Select the topic named in the G2 follow-only decision.")
    return decisions[0]
