"""Exploratory weighting and overlap checks on the follow-only cohort."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from math import isclose

import numpy as np

from . import analysis_freeze, rq3
from .analysis_inputs import require_retained_interfaces
from .config import PROJECT_ROOT, load_paths
from .follow_index import FollowIndex, private_directory
from .follow_only import (
    BRIDGE_LIMIT, DRAWS, ROLES, SEED as BOOTSTRAP_SEED,
    _direct_links, _exclusive_posts, _filter_posts, _matched_posts, _scored_posts,
)
from .inference import _bootstrap_totals, interval_summary
from .pass1_state import write_json
from .proximity import PRIMARY, pair_strata, require_proximity, retained_edges
from .results_manifest import generation_record
from .rq1 import CONTRASTS, LAYERS, cohort_variants, contrast_name, difference, distinct_pairs, induce, share
from .rq2_decomposition import _post_differences, _post_gap

SEED = 20261211
PERMUTATIONS = 500
MIN_PARTNERS = 5
REACTIONS = ("reply", "repost")
QUOTE_REPOST = ("quote", "repost")
REACTOR_BANDS = (("2", 2), ("3-5", 5), ("6-20", 20), ("more_than_20", float("inf")))
REPOSTER_BANDS = (("1", 1), ("2-3", 3), ("4-10", 10), ("11-30", 30), ("more_than_30", float("inf")))


def _scored_dyads(edges, scores):
    pairs = set().union(*(distinct_pairs(edges[layer]) for layer in LAYERS))
    unscored = (None, None)
    dyads = {}
    for a, b in sorted(pairs):
        score = scores.get((a, b), unscored)
        reverse = (b, a)
        if (reverse in pairs or reverse in scores) and score != scores.get(reverse, unscored):
            raise RuntimeError("Follow overlap scores disagree between directions of a cohort pair.")
        stratum, percentile = score
        if percentile is not None:
            if stratum not in ("far", "near"):
                raise RuntimeError("A scored cohort pair is missing its primary overlap class.")
            dyads[min(a, b), max(a, b)] = stratum == "far"
    return dyads


@dataclass(frozen=True)
class _ScoredFold:
    number: int
    training: rq3.Training
    link_dyads: np.ndarray
    link_ends: np.ndarray
    partner_dyads: np.ndarray
    partner_ends: np.ndarray
    scored_partners: np.ndarray

    def low_partners(self, low):
        return np.bincount(self.partner_ends[:, low[self.partner_dyads]].ravel(), minlength=len(self.scored_partners))


def _prepare_folds(edges, cohort, dyads):
    dyad_index = {pair: i for i, pair in enumerate(dyads)}
    accounts = dict.fromkeys(cohort)
    folds = rq3.split_folds((edge for layer in LAYERS for edge in edges[layer]), rq3.SEED)
    prepared = []
    for fold in folds:
        training = rq3.rank_training(fold, accounts)
        links, indices = [], []
        for actor, target, layer in training.links:
            a, b = training.accounts[actor], training.accounts[target]
            index = dyad_index.get((min(a, b), max(a, b)))
            if index is not None:
                links.append((actor, target, layer))
                indices.append(index)
        link_ends = rq3._endpoints(links)
        link_dyads = np.array(indices, dtype=np.intp)
        partner_dyads, first = np.unique(link_dyads, return_index=True)
        partner_ends = link_ends[:, first]
        scored_partners = np.bincount(partner_ends.ravel(), minlength=len(accounts))
        prepared.append(_ScoredFold(fold.number, training, link_dyads, link_ends,
                                    partner_dyads, partner_ends, scored_partners))
    return prepared


def _first_removed(held_out, order):
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    return rank[held_out.link_ends].min(axis=0)


def _retained(first_removed, selected_links, budgets, size):
    lost = np.bincount(first_removed[selected_links], minlength=size).cumsum()
    total = int(lost[-1]) if size else 0
    return 1 - lost[budgets - 1] / total if total else np.full(len(budgets), np.nan)


def _spearman(folds, counts, eligible):
    if np.count_nonzero(eligible) < 2:
        return np.nan
    left, right = (low[eligible] / fold.scored_partners[eligible] for fold, low in zip(folds, counts, strict=True))
    correlations, _ = rq3.rank_statistics(left[:, None], right, 0)
    return correlations[0]


def _defined(value):
    return float(value) if np.isfinite(value) else None


def _shuffle_summary(values):
    summary = interval_summary(values, PERMUTATIONS)
    summary.pop("median")
    valid = values[np.isfinite(values)]
    return {**summary, "mean": float(valid.mean()) if len(valid) else None}


def _evaluate_order(training, held_out, low):
    size = len(training.training.accounts)
    budgets = np.array([rq3._budget(size, pct) for pct in rq3.PERCENTAGES])
    degree_first = _first_removed(held_out, rq3._descending(training.training.total_degree))
    folds = (training, held_out)
    eligible = (training.scored_partners >= MIN_PARTNERS) & (held_out.scored_partners >= MIN_PARTNERS)

    def measure(status):
        counts = tuple(fold.low_partners(status) for fold in folds)
        targeted_first = _first_removed(held_out, rq3._descending(counts[0]))
        links = status[held_out.link_dyads]
        targeted = _retained(targeted_first, links, budgets, size)
        high_degree = _retained(degree_first, links, budgets, size)
        return targeted, high_degree, _spearman(folds, counts, eligible), targeted_first

    targeted, high_degree, persistence, targeted_first = measure(low)
    held_low = low[held_out.link_dyads]
    targeted_high = _retained(targeted_first, ~held_low, budgets, size)
    degree_high = _retained(degree_first, ~held_low, budgets, size)
    rng = np.random.default_rng(np.random.SeedSequence([SEED, training.number]))
    target_draws, difference_draws = np.empty((2, PERMUTATIONS, len(budgets)))
    persistence_draws = np.empty(PERMUTATIONS)
    for draw in range(PERMUTATIONS):
        shuffled_target, shuffled_degree, persistence_draws[draw], _ = measure(rng.permutation(low))
        target_draws[draw] = shuffled_target
        difference_draws[draw] = shuffled_target - shuffled_degree

    return {
        "training_fold": training.number, "evaluation_fold": held_out.number,
        "held_out_links": {"low_overlap": int(held_low.sum()), "high_overlap": int((~held_low).sum())},
        "removal_curve": [
            {"removed_percent": pct, "removed_count": int(budgets[i]),
             "low_overlap": {"targeted_retained_share": _defined(targeted[i]),
                             "high_degree_retained_share": _defined(high_degree[i]),
                             "targeted_shuffle": _shuffle_summary(target_draws[:, i]),
                             "targeted_minus_high_degree": {
                                 "observed": _defined(targeted[i] - high_degree[i]),
                                 "shuffle": _shuffle_summary(difference_draws[:, i]),
                             }},
             "high_overlap": {"targeted_retained_share": _defined(targeted_high[i]),
                              "high_degree_retained_share": _defined(degree_high[i])}}
            for i, pct in enumerate(rq3.PERCENTAGES)
        ],
        "persistence": {"accounts": int(eligible.sum()), "spearman": _defined(persistence),
                        "shuffle": _shuffle_summary(persistence_draws)},
    }


def _concentration(folds, low):
    endpoints = np.concatenate([fold.link_ends for fold in folds], axis=1)
    link_is_low = low[np.concatenate([fold.link_dyads for fold in folds])]
    size = len(folds[0].training.accounts)
    top = (1, 10)
    result = {"top_percent": top}
    for name, links in (("low_overlap", endpoints[:, link_is_low]), ("high_overlap", endpoints[:, ~link_is_low]),
                        ("all_scored", endpoints)):
        counts = np.bincount(links.ravel(), minlength=size)
        result[name] = {"links": links.shape[1], "both_roles": rq3._concentration(dict(enumerate(counts)), top)}
    return result


def _rq2(edges, cohort, scores):
    dyads = _scored_dyads(edges, scores)
    low = np.array(list(dyads.values()), dtype=bool)
    folds = _prepare_folds(edges, cohort, dyads)
    return {
        "fold_seed": rq3.SEED, "shuffle_seed": SEED, "layers": LAYERS, "link_unit": rq3.LINK_UNIT,
        "scored_unordered_pairs": len(low), "low_overlap_unordered_pairs": int(low.sum()),
        "persistence_min_scored_partners_per_fold": MIN_PARTNERS,
        "fold_orders": [_evaluate_order(a, b, low) for a, b in (folds, folds[::-1])],
        "concentration": _concentration(folds, low), "interpretation": BRIDGE_LIMIT,
    }


def _bootstrap_samples(by_author, stream):
    totals = np.stack([by_author[a] for a in sorted(by_author)])
    seed = int.from_bytes(sha256(stream.encode("ascii")).digest()[:8], "little")
    rng = np.random.default_rng(np.random.SeedSequence([BOOTSTRAP_SEED, seed]))
    numerators, denominators = totals[:, 0], totals[:, 1]
    if len(totals) == 1:
        return np.tile(numerators[0] / denominators[0], (DRAWS, 1))
    return _bootstrap_totals(numerators, denominators, DRAWS, rng)


def _bootstrap(by_author, stream):
    if not by_author:
        return interval_summary([], DRAWS)
    samples = _bootstrap_samples(by_author, stream)
    gap = samples[:, 0] if samples.shape[1] == 1 else samples[:, 0] - samples[:, 1]
    return interval_summary(gap, DRAWS, scale=100)


def _post_weighted(rows, stream):
    totals = defaultdict(lambda: np.zeros((2, 1)))
    for author, gap in rows:
        totals[author] += [[gap], [1]]
    return {
        "estimate": share(100 * sum(gap for _, gap in rows), len(rows)),
        "posts": len(rows), "authors": len(totals), "author_bootstrap_pp": _bootstrap(totals, stream),
    }


def _reactor_weighted(posts, authors, percentile, stream, reactions):
    totals = defaultdict(lambda: np.zeros((2, 2)))
    for post, layers in posts.items():
        for i, layer in enumerate(reactions):
            pairs = layers[layer]
            totals[authors[post]][:, i] += [sum(map(percentile, pairs)), len(pairs)]
    sums, counts = sum(totals.values(), np.zeros((2, 2)))
    means = [share(100 * subtotal, count) for subtotal, count in zip(sums, counts, strict=True)]
    return {
        "estimate": difference(*means), "layer_means": dict(zip(reactions, means, strict=True)),
        "scored_reactors": dict(zip(reactions, map(int, counts), strict=True)),
        "author_bootstrap_pp": _bootstrap(totals, stream),
    }


def _post_fixed_effect(posts, authors, gaps, stream, reactions):
    totals = defaultdict(lambda: np.zeros((2, 1)))
    for post, gap in gaps:
        r, s = (len(posts[post][layer]) for layer in reactions)
        weight = r * s / (r + s)
        totals[authors[post]] += [[weight * gap], [weight]]
    numerator, denominator = sum(totals.values(), np.zeros((2, 1))).ravel()
    return {
        "estimate": share(100 * float(numerator), float(denominator)), "units": "percentile points",
        "posts": len(gaps), "authors": len(totals), "author_bootstrap_pp": _bootstrap(totals, stream),
    }


def _by_reposters(posts, percentile):
    bands = {name: [] for name, _ in REPOSTER_BANDS}
    for layers in posts.values():
        counts = [len(layers[layer]) for layer in REACTIONS]
        means = [sum(map(percentile, layers[layer])) / count for layer, count in zip(REACTIONS, counts, strict=True)]
        bands[next(name for name, maximum in REPOSTER_BANDS if counts[1] <= maximum)].append(counts + means)
    rows = []
    for name, values in bands.items():
        replies, reposts, reply, repost = map(sum, zip(*values)) if values else (0, 0, 0, 0)
        rows.append({"scored_reposters": name, "posts": len(values), "replies": replies, "reposts": reposts,
                     "reply_mean": share(100 * reply, len(values)), "repost_mean": share(100 * repost, len(values))})
    return rows


def _pair_weighted(edges, percentiles):
    values = {layer: [percentiles[pair] for pair in sorted(distinct_pairs(edges[layer])) if pair in percentiles]
              for layer in REACTIONS}
    means = [share(100 * sum(scores), len(scores)) for scores in values.values()]
    return {"estimate": difference(*means), "scored_pairs": {layer: len(scores) for layer, scores in values.items()}}


def _contrast_descriptions(topic, posts, authors, percentile, published, links, reactions):
    name = "primary" if reactions == REACTIONS else contrast_name(*reactions)
    stream = topic if reactions == REACTIONS else f"{topic}.{name}"
    gaps = list(_post_differences(posts, *reactions, percentile))
    equal_posts = _post_weighted([(authors[post], gap) for post, gap in gaps], f"{topic}.{name}")
    estimate, expected = equal_posts["estimate"], published["estimate"]
    agrees = (estimate is None and expected is None) or (
        estimate is not None and type(expected) in (int, float) and isclose(estimate, expected, rel_tol=0, abs_tol=1e-9)
    )
    if not agrees or any(type(published[key]) is not int or equal_posts[key] != published[key]
                         for key in ("posts", "authors")):
        raise RuntimeError(f"The equal-post estimate or support differs from the published {name} result.")

    def linked(pair):
        return any(links[pair])

    direct = _post_weighted([(authors[post], gap) for post, gap in _post_differences(posts, *reactions, linked)],
                            f"{stream}.direct_link_same_post")
    means = _post_gap(posts, *reactions, linked)["layers"]
    direct.update(units="percentage points", layer_means={layer: None if mean is None else 100 * mean
                                                         for layer, mean in means.items()})
    linked_posts = _filter_posts(posts, linked, reactions)
    linked_gaps = [(authors[post], gap) for post, gap in _post_differences(linked_posts, *reactions, percentile)]
    bands = {name: [] for name, _ in REACTOR_BANDS}
    for post, gap in gaps:
        count = sum(len(posts[post][layer]) for layer in reactions)
        band = next(name for name, maximum in REACTOR_BANDS if count <= maximum)
        bands[band].append((authors[post], gap))
    return {
        "units": "percentile points", "bootstrap_seed": BOOTSTRAP_SEED, "equal_post_weights": equal_posts,
        "equal_reactor_weights": _reactor_weighted(posts, authors, percentile, f"{stream}.reactor_weights", reactions),
        "by_scored_reactors": {band: _post_weighted(rows, f"{stream}.reactors.{band}") for band, rows in bands.items()},
        "post_fixed_effect": _post_fixed_effect(posts, authors, gaps, f"{stream}.post_fixed_effect", reactions),
        "direct_link_same_post": direct,
        "linked_pairs_only": _post_weighted(linked_gaps, f"{stream}.linked_pairs_only") | {"units": "percentile points"},
    }


def _three_reactions(topic, posts, authors, percentile):
    totals = defaultdict(lambda: np.zeros((2, len(LAYERS))))
    sums = np.zeros(len(LAYERS))
    for post, layers in posts.items():
        means = [sum(map(percentile, layers[layer])) / len(layers[layer]) for layer in LAYERS]
        totals[authors[post]] += [means, [1] * len(LAYERS)]
        sums += means
    means = {layer: share(100 * float(total), len(posts)) for layer, total in zip(LAYERS, sums, strict=True)}
    samples = _bootstrap_samples(totals, f"{topic}.three_reactions") if totals else np.empty((0, len(LAYERS)))
    draws = dict(zip(LAYERS, samples.T, strict=True))
    return {
        "units": "percentile points", "bootstrap_seed": BOOTSTRAP_SEED,
        "posts": len(posts), "authors": len(totals), "layer_means": means,
        "contrasts": {
            contrast_name(left, right): {
                "estimate": difference(means[left], means[right]),
                "author_bootstrap_pp": interval_summary(draws[left] - draws[right], DRAWS, scale=100),
            }
            for left, right in CONTRASTS
        },
    }


def _rq1(topic, edges, scores, published, index):
    percentiles = {pair: values[1] for pair, values in scores.items() if values[1] is not None}
    authors, scored = _scored_posts(edges, percentiles)
    primary_posts = _matched_posts(scored, REACTIONS)
    quote_posts = _matched_posts(scored, QUOTE_REPOST)
    links = _direct_links(index, primary_posts | quote_posts)
    percentile = percentiles.__getitem__
    primary = _contrast_descriptions(topic, primary_posts, authors, percentile, published["primary"], links, REACTIONS)
    primary["distinct_cohort_pairs"] = _pair_weighted(edges, percentiles)
    primary["by_scored_reposters"] = _by_reposters(primary_posts, percentile)
    quote = _contrast_descriptions(topic, quote_posts, authors, percentile,
                                   published["secondary"]["quote_minus_repost"], links, QUOTE_REPOST)
    exclusive = _exclusive_posts(quote_posts, QUOTE_REPOST)
    gaps = [(authors[post], gap) for post, gap in _post_differences(exclusive, *QUOTE_REPOST, percentile)]
    quote["exclusive_reactors"] = _post_weighted(gaps, f"{topic}.quote_minus_repost.exclusive_reactors")
    return {
        "rq1": primary, "rq1_quote_minus_repost": quote,
        "rq1_three_reactions": _three_reactions(topic, _matched_posts(scored, LAYERS), authors, percentile),
    }


def run_follow_exploratory(topic, *, project=PROJECT_ROOT, command=None):
    plan = (project / "analysis_plan.md").read_bytes()
    analysis_freeze.require_follow_amendment(plan.decode("utf-8-sig"))
    paths = load_paths(project)
    interactions, _, _, pass2_digest, reuse_key = require_retained_interfaces(paths, topic, project=project)
    path, receipt = require_proximity(paths, topic, project, pass2_digest)
    scores = pair_strata(path, (PRIMARY, "overlap_percentile"))
    edges = retained_edges(interactions)
    common = cohort_variants(edges)["common"]
    induced, cohort = induce(edges, common), common["reply"]
    results = project / "results"
    main = (results / f"follow_only_{topic}.json").read_bytes()
    index = FollowIndex(private_directory(paths, project) / "index")
    rq1 = _rq1(topic, induced, scores, json.loads(main)["rq1"], index)
    rq2 = _rq2(induced, cohort, scores)
    generation = generation_record(
        project, command or f"python -m wtad follow-exploratory --topic {topic}",
        config_names=("pass2.toml",), plan_sha256=sha256(plan).hexdigest(),
        pass1_reuse_key=reuse_key, pass2_manifest_sha256=pass2_digest, proximity_sha256=receipt["pairs_sha256"],
        follow_only_sha256=sha256(main).hexdigest(),
    )
    generation.pop("utc_time")
    generation.pop("git")
    output = results / f"follow_exploratory_{topic}.json"
    write_json(output, {"status": "exploratory", "synthetic": False, "topic": topic, "role": ROLES[topic],
                        "common_cohort_accounts": len(cohort), **rq1, "rq2": rq2, "generation": generation})
    print(f"results/{output.name}")
