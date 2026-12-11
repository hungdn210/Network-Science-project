"""Count live-sample support without computing proximity or contrasts."""

from collections import Counter
from contextlib import closing
import json

from ..config import PROJECT_ROOT
from ..pass1_state import write_json
from .sample import (CONTRASTS, STATUSES, account_info, cohort_posts, connect, coverage, needed_accounts,
                     now_us, posts_and_cohort, private_directory, topic_flag, window)


def _contrast_counts(posts, usable):
    contrasts = {}
    for left, right in CONTRASTS.values():
        before, after = [], []
        for author, layers in posts.values():
            if left in layers and right in layers:
                before.append(author)
                if author in usable and usable.intersection(layers[left]) and usable.intersection(layers[right]):
                    after.append(author)
        contrasts[f"{left}+{right}"] = {
            "before_follow_lists": {"posts": len(before), "authors": len(set(before))},
            "with_nonempty_lists": {"posts": len(after), "authors": len(set(after))},
        }
    return contrasts


def support(db, topic, posts, info, cohort):
    accounts = needed_accounts(posts)
    statuses = Counter(info.get(did, ("pending",))[0] for did in accounts)
    usable = {did for did, (status, _, size) in info.items() if status == "complete" and size}
    start, stop = window()
    total, deleted = db.execute("""
        SELECT count(*), coalesce(sum(deleted), 0) FROM posts
        WHERE topics & ? AND time_us >= ? AND time_us < ?
    """, (topic_flag(topic), start, stop)).fetchone()
    return {
        "topic": topic, **coverage(db), "posts": total, "deleted_posts": deleted, "needed_posts": len(posts),
        "needed_accounts": len(accounts), "needed_accounts_by_status": {key: statuses[key] for key in STATUSES},
        "needed_accounts_with_follow_rows": len(info),
        "accounts_with_usable_lists": len(usable), "usable_list_share": len(usable) / len(accounts) if accounts else None,
        "follow_list_share": statuses["complete"] / len(accounts) if accounts else None,
        "follow_rows": db.execute("SELECT count(*) FROM follows").fetchone()[0],
        "follow_count_distribution": dict(sorted(Counter(count for _, count, _ in info.values()
                                                        if count is not None).items())),
        "layer_combinations": _contrast_counts(posts, usable),
        "cohort_accounts": len(cohort),
        "cohort_layer_combinations": _contrast_counts(cohort_posts(posts, cohort), usable),
    }


def run(topic, *, project=PROJECT_ROOT):
    directory = private_directory(project)
    with closing(connect(directory / "sample.sqlite")) as db:
        db.execute("BEGIN")
        posts, cohort = posts_and_cohort(db, topic, now_us())
        report = support(db, topic, posts, account_info(db, needed_accounts(posts)), cohort)
    write_json(directory / f"support_{topic}.json", report)
    print(json.dumps(report, indent=2))
    return report
