"""Apply the frozen December follow-only estimand to a finished live sample."""

from collections import Counter
from contextlib import closing
from datetime import UTC, datetime, timedelta
from hashlib import file_digest
from importlib.metadata import version
import json
import platform
from tempfile import TemporaryDirectory
from pathlib import Path

from .. import follow_only, proximity
from ..config import PROJECT_ROOT
from ..pass1_state import file_sha256, run_lock, write_json
from . import randomization
from .index import build_index
from .sample import (CAP, COHORT_CONTRASTS, CONTRASTS, HOUR, POST_WINDOW, REACTION_AGE, SEED, TOPICS,
                     account_info, connect, micros, needed_accounts, now_us, post_accounts, posts_and_cohort,
                     private_directory, window)
from .support import support

INCOMPLETE_FROM = datetime(2026, 12, 23, tzinfo=UTC)
PRIMARY = "quote_minus_repost"
MIN_POSTS, MIN_AUTHORS, MIN_LIST_SHARE = 500, 300, .85
MIN_COHORT_POSTS, MIN_COHORT_AUTHORS = 200, 100


def _day(stamp):
    return (datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=stamp)).date().isoformat()


def _check(db, current, *, pilot, incomplete):
    if incomplete and current < micros(INCOMPLETE_FROM):
        raise ValueError("--incomplete is available from 23 December 2026 UTC.")
    if pilot:
        if incomplete:
            raise ValueError("Use --pilot and --incomplete separately.")
        if not db.execute("SELECT 1 FROM metadata WHERE key='synthetic' AND value='1'").fetchone():
            raise ValueError("--pilot requires a synthetic sample marker.")
        return
    end = window()[1] + REACTION_AGE
    if current < end:
        raise ValueError("The post window and 48-hour reaction window must have passed.")
    collected = db.execute("SELECT value FROM metadata WHERE key='post_window'").fetchone()
    if (collected is None or tuple(json.loads(collected[0])) != window()
            or db.execute("SELECT cursor FROM harvest").fetchone()[0] < end):
        raise ValueError("The harvest has yet to reach the end of the reaction window.")


def _numeric_posts(posts, numbers):
    authors, pairs = {}, {}
    for post, (_, (author, layers)) in enumerate(sorted(posts.items())):
        authors[post] = numbers[author]
        pairs[post] = {layer: [(numbers[actor], numbers[author]) for actor in sorted(actors)]
                       for layer, actors in layers.items()}
    return authors, pairs


def _scorable(index, links):
    degrees = dict(zip(index.users, map(int, index.offsets[1:] - index.offsets[:-1]), strict=True))
    eligible = {pair for pair, (ab, ba) in links.items()
                if degrees.get(pair[0], 0) > ab and degrees.get(pair[1], 0) > ba}
    return eligible if len(eligible) >= proximity.MIN_BIN_PAIRS else set()


def _scores(index, pairs):
    rows = list(proximity.score_pairs(index, pairs))
    proximity.assign_strata(rows)
    scores = {(row["actor"], row["target_author"]): row["overlap_percentile"]
              for row in rows if row.get("overlap_percentile") is not None}
    counts = Counter(row["status"] for row in rows)
    return scores, {key: counts[key] for key in proximity.STATUS}


def _post_counts(posts, authors):
    return {"posts": len(posts), "authors": len({authors[post] for post in posts})}


def _require_support(before, primary, authors):
    counts = _post_counts(primary, authors)
    if (counts["posts"] < MIN_POSTS or counts["authors"] < MIN_AUTHORS
            or (before["follow_list_share"] or 0) < MIN_LIST_SHARE):
        raise ValueError(f"Section 14.5 support fell below 500 posts, 300 authors or 85% follow-list coverage. "
                         f"Observed {counts['posts']} posts and {counts['authors']} authors with both layers. "
                         "Run live-support for the follow-list counts.")


def _estimate(topic, name, posts, authors, scores, layers):
    return follow_only._estimate(f"live.{topic}.{name}", posts, authors, scores.__getitem__,
                                 "percentile points", *layers)


def _decision(estimate, null):
    interval = estimate["author_bootstrap_pp"]["interval95"]
    null_interval = null["null_interval_95"]
    below_zero = interval is not None and interval[1] < 0
    below_null = null_interval is not None and null["observed_gap"] is not None and null["observed_gap"] < null_interval[0]
    negative = estimate["estimate"] is not None and estimate["estimate"] < 0
    if below_zero and below_null:
        return "Repeated"
    if negative and below_zero != below_null:
        return "Partly repeated"
    return "Not repeated"


def _decisions(estimates, contrasts):
    name = f"cohort_{PRIMARY}"
    cohort = estimates[name]
    enough = cohort["posts"] >= MIN_COHORT_POSTS and cohort["authors"] >= MIN_COHORT_AUTHORS
    return {"all_accounts": _decision(estimates[PRIMARY], contrasts[PRIMARY]),
            "cohort": _decision(cohort, contrasts[name]) if enough else "Too few posts"}


def _prepare(db, topic, current, scratch, *, pilot, incomplete, exploratory=False):
    _check(db, current, pilot=pilot, incomplete=incomplete)
    posts, cohort = posts_and_cohort(db, topic, max(current, window()[1] + REACTION_AGE) if pilot else current)
    accounts = needed_accounts(posts)
    info = account_info(db, accounts)
    pending = {did for did in accounts if info.get(did, ("pending",))[0] == "pending"}
    if pending and not incomplete:
        raise ValueError(f"{len(pending)} needed accounts are still pending. Run live-follows.")
    before = support(db, topic, posts, info, cohort)
    eligible = {uri: post for uri, post in posts.items() if pending.isdisjoint(post_accounts(post))}
    kept_accounts = needed_accounts(eligible)
    index, numbers = build_index(db, info, kept_accounts, scratch)
    authors, pairs = _numeric_posts(eligible, numbers)
    links = follow_only._direct_links(index, pairs)
    scorable = _scorable(index, links)
    matched = {name: follow_only._filter_posts(pairs, scorable.__contains__, layers)
               for name, layers in CONTRASTS.items()}
    if not pilot:
        _require_support(before, matched[PRIMARY], authors)
    scores, pair_coverage = _scores(index, links)
    if scores.keys() != scorable:
        raise RuntimeError("Blinded pair support differs from the scored reference.")
    members = {numbers[did] for did in cohort & kept_accounts}
    cohort_pairs = {pair for pair in scorable if pair[0] in members and pair[1] in members}
    matched.update({name: follow_only._filter_posts(pairs, cohort_pairs.__contains__, layers)
                    for name, layers in COHORT_CONTRASTS.items()})
    if exploratory:
        return index, authors, pairs, scores, matched, members
    estimates = {name: _estimate(topic, name, matched[name], authors, scores, layers)
                 for name, layers in (CONTRASTS | COHORT_CONTRASTS).items()}
    for name in (PRIMARY, "reply_minus_repost"):
        layers = CONTRASTS[name]
        subset = follow_only._filter_posts(matched[name], lambda pair: not any(links[pair]), layers)
        suffix = f"{name}_no_direct_follow"
        estimates[suffix] = _estimate(topic, suffix, subset, authors, scores, layers)
        reference = f"{name}_all_pairs_on_no_direct_follow_posts"
        estimates[reference] = _estimate(topic, reference, {post: matched[name][post] for post in subset},
                                         authors, scores, layers)
    counts = {
        "support": before, "pending_accounts": len(pending), "posts_dropped_for_pending_accounts": len(posts) - len(eligible),
        "eligible_posts": len(eligible), "eligible_accounts": len(kept_accounts),
        "distinct_pairs": len(links), "percentile_pairs": len(scores), "distinct_pairs_by_status": pair_coverage,
        "eligible_contrasts_before_scoring": {name: _post_counts(follow_only._matched_posts(pairs, layers), authors)
                                              for name, layers in CONTRASTS.items()},
    }
    return ({"counts": counts, "estimates": estimates,
             "direct_links": follow_only._direct_link_shares(matched[PRIMARY], links)},
            index.null_network(), index.users, scores, matched)


def run(topic, *, pilot=False, incomplete=False, project=PROJECT_ROOT, now=now_us):
    directory = private_directory(project)
    database = directory / "sample.sqlite"
    if not database.is_file():
        raise ValueError("No live sample exists. Run live-harvest first.")
    current = now()
    with run_lock(directory / f"analysis_{topic}"), TemporaryDirectory(dir=directory) as workspace:
        scratch = Path(workspace)
        with run_lock(directory / "harvest"), run_lock(directory / "follows"), closing(connect(database)) as db:
            result, network, users, scores, posts = _prepare(db, topic, current, scratch, pilot=pilot, incomplete=incomplete)
            if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                raise RuntimeError("The live database is busy. Try analysis again after the current reader finishes.")
            with database.open("rb") as data:
                digest = file_digest(data, "sha256").hexdigest()
        result["null"] = randomization.run(network, users, scores, posts, scratch, pilot=pilot)
        result.update({
            "topic": topic, "role": "primary" if topic == TOPICS[0] else "replication",
            "mode": "pilot" if pilot else "incomplete" if incomplete else "complete",
            "window": {"post_start_utc": POST_WINDOW[0].date().isoformat(),
                       "post_end_utc_exclusive": POST_WINDOW[1].date().isoformat(),
                       "reaction_end_utc": _day(window()[1] + REACTION_AGE)},
            "rules": {"language": "en or en-*", "dictionary": "strict v0", "reaction_hours": REACTION_AGE / HOUR,
                      "reactor_cap_per_post_layer": CAP, "reactor_seed": SEED,
                      "sample": "Mature undeleted posts with undeleted reactions in at least two layers.",
                      "reference": "Distinct sampled reactor-author pairs across all three layers.",
                      "in_degrees": "Followers among downloaded accounts only.", "post_weights": "equal",
                      "bootstrap_draws": follow_only.DRAWS, "bootstrap_seed": follow_only.SEED,
                      "minimum_support": {"posts": MIN_POSTS, "authors": MIN_AUTHORS, "follow_share": MIN_LIST_SHARE},
                      "archive_comparison_cohort": "all retained accounts"},
            "decision": _decisions(result["estimates"], result["null"]["contrasts"]) if topic == TOPICS[0] else None,
            "generation": {"day_utc": _day(current), "database_sha256": digest,
                           "plan_sha256": file_sha256(project / "analysis_plan.md"),
                           "package_versions": {"python": platform.python_version(), **{
                               name: version(name) for name in ("wtad", "numpy", "numba", "scipy", "pyarrow")}}},
        })
        output = project / "results" / f"live_2026_{topic}.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        write_json(output, result)
    return output
