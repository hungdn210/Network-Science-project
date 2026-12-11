"""Count overlap between the retained follow-only topic samples."""

from hashlib import sha256
import json

from . import analysis_freeze
from .config import PROJECT_ROOT, load_paths
from .follow_only import ROLES, _load_inputs, _matched_posts, _scored_posts
from .pass1_state import write_json
from .results_manifest import generation_record
from .rq1 import LAYERS, cohort_variants, distinct_pairs, induce


def _topic_sets(edges, scores):
    common = cohort_variants(edges)["common"]
    induced = induce(edges, common)
    authors, scored = _scored_posts(induced, scores)
    posts = set(_matched_posts(scored))
    return {"accounts": common["reply"], "posts": posts, "authors": {authors[post] for post in posts},
            "directed_pairs": set().union(*(distinct_pairs(induced[layer]) for layer in LAYERS))}


def _check_counts(path, contents, counts):
    try:
        published = json.loads(contents)
        primary = published["rq1"]["primary"]
        expected = {"accounts": published["common_cohort_accounts"], "posts": primary["posts"],
                    "authors": primary["authors"]}
    except (ValueError, KeyError, TypeError):
        raise RuntimeError(f"Missing or invalid cohort, post or author counts in {path.name}.") from None
    for name, count in expected.items():
        if type(count) is not int or count != counts[name]:
            raise RuntimeError(f"{name.capitalize()} count differs from {path.name}.")


def run_topic_overlap(*, project=PROJECT_ROOT, command="python -m wtad topic-overlap"):
    plan = (project / "analysis_plan.md").read_bytes()
    analysis_freeze.require_follow_amendment(plan.decode("utf-8-sig"))
    paths = load_paths(project)
    results = project / "results"
    samples, counts, inputs = {}, {}, {}
    for topic in ROLES:
        published = results / f"follow_only_{topic}.json"
        contents = published.read_bytes()
        _, edges, scores, source = _load_inputs(paths, topic, project)
        samples[topic] = groups = _topic_sets(edges, scores)
        counts[topic] = {name: len(group) for name, group in groups.items()}
        _check_counts(published, contents, counts[topic])
        inputs[topic] = source | {"follow_only_sha256": sha256(contents).hexdigest()}
    left, right = samples.values()
    output = results / "topic_overlap.json"
    write_json(output, {
        "status": "descriptive", "topics": counts,
        "intersection": {name: len(group & right[name]) for name, group in left.items()},
        "generation": generation_record(project, command, config_names=("pass2.toml",),
                                        plan_sha256=sha256(plan).hexdigest(), topic_inputs=inputs),
    })
    print(f"results/{output.name}")
