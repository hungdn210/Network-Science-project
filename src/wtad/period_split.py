"""Compare retained topic post gaps before and from 6 February 2024."""

from . import follow_only
from .comparison import DRAWS, SEED, _gaps, _paired_estimates, _publishable, _published, _rng, _topic_inputs
from .config import PROJECT_ROOT, load_paths
from .pass1_state import file_sha256, write_json
from .results_manifest import generation_record
from .rq1 import CONTRASTS, contrast_name

SPLIT = 202402060000


def _split(posts, times):
    before, after, untimed = {}, {}, 0
    for post, layers in posts.items():
        if post not in times:
            untimed += 1
        elif times[post] < SPLIT:
            before[post] = layers
        else:
            after[post] = layers
    return before, after, untimed


def _period_contrast(stream, before, after, untimed, authors, scores, left, right):
    first = _gaps(before, authors, scores, left, right)
    second = _gaps(after, authors, scores, left, right)
    newer, older, difference = _paired_estimates(second, first, _rng(stream))
    before_visible, after_visible = _publishable(len(before)), _publishable(len(after))
    hidden = {"estimate": None, "ci95": None}
    return {
        "before": (older | {"posts": len(before), "authors": len(first)}) if before_visible else
                  (hidden | {"posts": None, "authors": None}),
        "after": (newer | {"posts": len(after), "authors": len(second)}) if after_visible else
                 (hidden | {"posts": None, "authors": None}),
        "difference": difference if before_visible and after_visible else hidden,
        "posts_without_time": untimed if _publishable(untimed) else None,
    }


def run_period_split(topic, *, project=PROJECT_ROOT):
    paths = load_paths(project)
    interactions, populations, _, scores, inputs = _topic_inputs(paths, topic, project)
    published = _published(project / "results", topic)
    times = follow_only._publication_times(interactions)
    contrasts = {}
    for population, edges in populations.items():
        authors, posts = follow_only._scored_posts(edges, scores)
        for left, right in CONTRASTS:
            name = contrast_name(left, right)
            before, after, untimed = _split(follow_only._matched_posts(posts, (left, right)), times)
            if len(before) + len(after) + untimed != published[population][name]["posts"]:
                raise ValueError(f"{population} {name} period counts differ from the published post count.")
            contrasts[population, left, right] = before, after, untimed, authors

    report = {"all_accounts": {}, "cohort": {}}
    percentiles = {pair: values[1] for pair, values in scores.items()}
    for (population, left, right), (before, after, untimed, authors) in contrasts.items():
        group = "cohort" if population == "same_authors" else population
        name = contrast_name(left, right)
        report[group][name] = _period_contrast(f"{topic}.period_split.{group}.{name}", before, after,
                                              untimed, authors, percentiles, left, right)
    output = project / "results" / f"period_split_{topic}.json"
    write_json(output, {
        "status": "exploratory", "topic": topic, "units": "percentile points", "split_date": "2024-02-06",
        "seed": SEED, "bootstrap_draws": DRAWS, **report,
        "generation": generation_record(
            project, f"python -m wtad period-split --topic {topic}", config_names=("pass2.toml",),
            plan_sha256=file_sha256(project / "analysis_plan.md"), **inputs),
    })
    return output
