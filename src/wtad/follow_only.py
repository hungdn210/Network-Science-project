"""Run the approved follow-only RQ1 and RQ2 estimands."""

from collections import Counter
from hashlib import sha256

import numpy as np
import pyarrow.parquet as pq

from . import analysis_freeze
from .analysis_inputs import require_retained_interfaces
from .config import PROJECT_ROOT, load_paths
from .follow_index import FollowIndex, private_directory
from .inference import same_post_inference
from .pass1_state import read_json, write_json
from .proximity import PRIMARY, _contains, pair_strata, require_proximity, retained_edges
from .results_manifest import generation_record
from .rq1 import LAYERS, cohort_variants, distinct_pairs, induce, post_reactions, share
from .rq2_decomposition import _post_differences, _post_gap, follow_only
from .rq3 import _concentration, follow_bridges

SEED = 20261210
DRAWS = 999
ROLES = dict(zip(analysis_freeze.G2_TOPICS, ("primary", "replication"), strict=True))
ROBUSTNESS_STRATA = ("adamic_adar_median", "jaccard_matched_median", "trimmed_overlap_median")
WINDOW_START, WINDOW_STOP = 202401180000, 202403190000
BRIDGE_LIMIT = (
    "One follow list enters every pair of an account. An unusual list for its size can produce low overlap "
    "with many partners in both folds. Persistence describes the account's position in the follow network. "
    "The analysis cannot establish whether the account chooses to reach across groups."
)


def _publication_times(interactions):
    rows = pq.read_table(interactions, columns=["target_post_id", "time"],
                         filters=[("layer", "=", "repost"), ("time_kind", "=", "source_post")])
    times = {}
    for row in rows.to_pylist():
        post, time = row["target_post_id"], row["time"]
        if time is not None and times.setdefault(post, time) != time:
            raise RuntimeError("Conflicting publication times for a target post in retained reposts.")
    return times


def _scored_posts(edges, scores):
    authors, reactors = post_reactions(edges)
    return authors, {
        post: {layer: [pair for actor in sorted(actors) if (pair := (actor, authors[post])) in scores]
               for layer, actors in layers.items()}
        for post, layers in reactors.items()
    }


def _matched_posts(posts, reactions=("reply", "repost")):
    return {post: layers for post, layers in posts.items() if all(layers.get(layer) for layer in reactions)}


def _filter_posts(posts, keep, reactions=("reply", "repost")):
    return _matched_posts({post: {layer: [pair for pair in pairs if keep(pair)] for layer, pairs in layers.items()}
                           for post, layers in posts.items()}, reactions)


def _exclusive_posts(posts, reactions):
    left, right = reactions
    exclusive = {}
    for post, layers in posts.items():
        both = set(layers[left]) & set(layers[right])
        exclusive[post] = {layer: [pair for pair in layers[layer] if pair not in both] for layer in reactions}
    return exclusive


def _require_support(path, primary, authors, all_retained):
    try:
        published = read_json(path)
        common = published["retained_common_cohort"]["same_post"]["reply+repost"]["matched_scorable"]
        retained = published["all_retained"]["same_post"]["reply+repost"]["matched_scorable"]
        support = (("Primary posts", len(primary), common["posts"]),
                   ("Primary authors", len({authors[post] for post in primary}), common["authors"]),
                   ("All-retained posts", len(all_retained), retained["posts"]))
    except (OSError, ValueError, KeyError, TypeError):
        raise RuntimeError(f"Missing or invalid published support in {path.name}.") from None
    for name, actual, expected in support:
        if type(expected) is not int or expected < 0:
            raise RuntimeError(f"Invalid published count for {name.lower()} in {path.name}.")
        if actual != expected:
            raise RuntimeError(f"{name} differ from published support in {path.name} ({actual} observed, {expected} published).")


def _direct_links(index, posts):
    pairs = {pair for layers in posts.values() for pairs in layers.values() for pair in pairs}
    accounts = sorted({account for pair in pairs for account in pair})
    outgoing = {account: index.outgoing(pos) for account, pos in zip(accounts, index.users.searchsorted(accounts), strict=True)
                if pos < len(index.users) and index.users[pos] == account}
    return {(a, b): (bool(_contains(outgoing[a], b)) if a in outgoing else False,
                     bool(_contains(outgoing[b], a)) if b in outgoing else False) for a, b in pairs}


def _direct_link_shares(posts, links):
    result = {}
    for layer in LAYERS:
        flags = [links[pair] for reactions in posts.values() for pair in reactions.get(layer, ())]
        total = len(flags)
        result[layer] = {"scored_units": total, "units": "percent", **{
            name: share(100 * count, total) for name, count in (
                ("reactor_follows_author", sum(a for a, _ in flags)),
                ("author_follows_reactor", sum(b for _, b in flags)),
                ("either", sum(a or b for a, b in flags)),
            )
        }}
    return result


def _estimate(stream, posts, authors, outcome, units, left="reply", right="repost"):
    stream_key = int.from_bytes(sha256(stream.encode("ascii")).digest()[:8], "little")
    rng = np.random.default_rng(np.random.SeedSequence([SEED, stream_key]))
    summary = _post_gap(posts, left, right, outcome)
    differences = [(authors[post], gap) for post, gap in _post_differences(posts, left, right, outcome)]
    inference = same_post_inference(differences, DRAWS, rng, include_account_ids=False)
    influence = max(((abs(row["change_from_full_pp"]), row["posts_removed"])
                     for row in inference["leave_one_target_author_out"] if row["change_from_full_pp"] is not None),
                    default=(None, None))
    return {
        "estimate": share(100 * sum(gap for _, gap in differences), summary["posts"]),
        "units": units, "posts": summary["posts"], "authors": inference["target_authors"],
        "layer_means": {layer: None if mean is None else 100 * mean for layer, mean in summary["layers"].items()},
        "bootstrap_stream_name": stream,
        "author_bootstrap_pp": inference["author_bootstrap_pp"],
        "leave_one_target_author_out": {"max_absolute_change_pp": influence[0], "posts_removed": influence[1]},
    }


def _rq1(topic, scored, authors, all_retained, retained_authors, scores, links, times):
    primary = _matched_posts(scored)
    tier_b = _filter_posts(primary, lambda pair: not any(links[pair]))
    exclusive = _exclusive_posts(primary, ("reply", "repost"))

    def percentile(name, posts, left="reply", right="repost", post_authors=authors):
        return _estimate(f"{topic}.{name}", posts, post_authors, lambda pair: scores[pair][1],
                         "percentile points", left, right)

    def far(name, posts, field=0):
        return _estimate(f"{topic}.{name}", posts, authors, lambda pair: scores[pair][field] == "far",
                         "percentage points")

    alternate_far = {}
    for field, name in enumerate(ROBUSTNESS_STRATA, start=2):
        variant = _filter_posts(primary, lambda pair: scores[pair][field] is not None)
        alternate_far[name] = {
            "far_share_difference": far(f"robustness.{name}", variant, field),
            "primary_far_share_on_same_posts": far(f"robustness.{name}.reference", {p: primary[p] for p in variant}),
        }

    window = {post: primary[post] for post, time in times.items() if post in primary and WINDOW_START <= time < WINDOW_STOP}
    return {
        "bootstrap_seed": SEED,
        "bootstrap_stream_rule": "NumPy SeedSequence of the seed and first eight SHA-256 bytes of the ASCII "
                                 "bootstrap_stream_name, interpreted as a little-endian integer.",
        "primary": percentile("primary", primary),
        "tier_b": percentile("tier_b", tier_b),
        "tier_a_on_tier_b_posts": percentile("tier_a_on_tier_b_posts", {p: primary[p] for p in tier_b}),
        "secondary": {
            "quote_minus_repost": percentile("secondary.quote_minus_repost", scored, "quote", "repost"),
            "reply_minus_quote": percentile("secondary.reply_minus_quote", scored, "reply", "quote"),
            "far_share_difference": far("secondary.far_share_difference", primary),
        },
        "direct_links": _direct_link_shares(primary, links),
        "robustness": {
            "alternative_far_shares": alternate_far,
            "all_retained": percentile("robustness.all_retained", all_retained, post_authors=retained_authors),
            "snapshot_window": percentile("robustness.snapshot_window", window),
            "exclusive_reactors": percentile("robustness.exclusive_reactors", exclusive),
        },
    }


def _low_overlap_concentration(edges, cohort, far_pairs):
    senders, recipients = Counter(dict.fromkeys(cohort, 0)), Counter(dict.fromkeys(cohort, 0))
    for layer in LAYERS:
        for actor, target in distinct_pairs(edges[layer]) & far_pairs:
            senders[actor] += 1
            recipients[target] += 1
    both = {account: senders[account] + recipients[account] for account in cohort}
    top = (1, 10)
    return {
        "links": sum(senders.values()), "top_percent": top,
        "share_definition": "Proportion of all low-overlap directed links held by the top accounts in each role, "
                            "rounding the budget up over the fixed cohort including accounts with zero links. "
                            "Each directed pair counts once per layer, pooled across layers. For both roles together, "
                            "each link contributes one endpoint to the sender and one to the recipient.",
        **{name: _concentration(counts, top) for name, counts in (
            ("senders", senders), ("recipients", recipients), ("both_roles", both),
        )},
    }


def _load_inputs(paths, topic, project):
    interactions, _, _, pass2_digest, reuse_key = require_retained_interfaces(paths, topic, project=project)
    path, receipt = require_proximity(paths, topic, project, pass2_digest)
    fields = (PRIMARY, "overlap_percentile", *ROBUSTNESS_STRATA)
    scores = {pair: values for pair, values in pair_strata(path, fields).items() if values[1] is not None}
    inputs = dict(pass1_reuse_key=reuse_key, pass2_manifest_sha256=pass2_digest,
                  proximity_sha256=receipt["pairs_sha256"])
    return interactions, retained_edges(interactions), scores, inputs


def run_follow_only(topic, *, project=PROJECT_ROOT, command=None):
    plan = (project / "analysis_plan.md").read_bytes()
    analysis_freeze.require_follow_amendment(plan.decode("utf-8-sig"))
    role = ROLES[topic]
    paths = load_paths(project)
    interactions, edges, scores, inputs = _load_inputs(paths, topic, project)
    cohorts = cohort_variants(edges)["common"]
    induced, cohort = induce(edges, cohorts), cohorts["reply"]
    authors, scored = _scored_posts(induced, scores)
    retained_authors, all_retained = _scored_posts(edges, scores)
    primary, all_retained = _matched_posts(scored), _matched_posts(all_retained)
    _require_support(project / "results" / f"proximity_feasibility_{topic}.json", primary, authors, all_retained)
    times = _publication_times(interactions)
    links = _direct_links(FollowIndex(private_directory(paths, project) / "index"), primary)
    rq1 = _rq1(topic, scored, authors, all_retained, retained_authors, scores, links, times)
    far_pairs = {pair for pair, values in scores.items() if values[0] == "far"}
    bridges = follow_bridges(induced, cohort, far_pairs)
    estimates = follow_only(induced, {pair: scores.get(pair, (None, None))[:2]
                                      for layer in LAYERS for pair in distinct_pairs(induced[layer])})
    output = project / "results" / f"follow_only_{topic}.json"
    write_json(output, {
        "synthetic": False, "topic": topic, "role": role, "branch": "follow_only", "effect_units": "proportion",
        "common_cohort_accounts": len(cohort), "low_overlap_bridges": bridges,
        "generation": generation_record(project, command or f"python -m wtad follow-only --topic {topic}",
                                        config_names=("pass2.toml",), plan_sha256=sha256(plan).hexdigest(),
                                        **inputs),
        "rq1": rq1,
        "rq2": {"low_overlap_bridges": bridges, "concentration": _low_overlap_concentration(induced, cohort, far_pairs),
                "interpretation": BRIDGE_LIMIT},
        **estimates,
    })
    print(f"results/{output.name}")
