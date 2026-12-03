"""Describe the observed reply–repost gap at comparable follow overlap.

Influence, homophily and shared environments can produce the same observed
pattern (L11, pp. 20–23). The follow snapshot has no edge dates.
"""

from collections import Counter

import numpy as np

from .inference import dyadic_intervals, same_post_inference
from .proximity import PRIMARY, STRATA
from .rq1 import CONTRASTS, contrast_name, distinct_pairs, post_reactions, share

LAYERS = ("reply", "repost")


def kitagawa(totals, crossing, strata):
    """Decompose two aggregate rates with symmetric reference weights and rates."""
    totals = np.asarray(totals, dtype=float)
    crossing = np.asarray(crossing, dtype=float)
    layer_totals = totals.sum(axis=1)
    marginal = np.divide(crossing.sum(axis=1), layer_totals, out=np.full(2, np.nan), where=layer_totals > 0)
    weights = np.divide(totals, layer_totals[:, None], out=np.full_like(totals, np.nan),
                        where=layer_totals[:, None] > 0)
    rates = np.divide(crossing, totals, out=np.full_like(totals, np.nan), where=totals > 0)
    layers = {layer: {"denominator": float(layer_totals[l]),
                      "crossing_rate": float(marginal[l]) if layer_totals[l] else None,
                      "strata": {stratum: {"denominator": float(totals[l, s]),
                                            "crossing": float(crossing[l, s]),
                                            "weight": float(weights[l, s]) if layer_totals[l] else None,
                                            "rate": float(rates[l, s]) if totals[l, s] else None}
                                  for s, stratum in enumerate(strata)}}
              for l, layer in enumerate(LAYERS)}
    active = totals.sum(axis=0) > 0
    identified = bool(layer_totals.all() and totals[:, active].all())
    composition = within = None
    if identified:
        w, c = weights[:, active], rates[:, active]
        composition = float((w[0] - w[1]) @ c.mean(axis=0))
        within = float(w.mean(axis=0) @ (c[0] - c[1]))
    return {"layers": layers, "delta": float(marginal[0] - marginal[1]) if layer_totals.all() else None,
            "composition": composition, "within_stratum_rate": within,
            "components_identified": identified}


def _totals(observations, strata):
    totals = np.zeros((2, len(strata)))
    crossings = np.zeros_like(totals)
    for layer, stratum, outcome, weight in observations:
        totals[layer, stratum] += weight
        crossings[layer, stratum] += weight * outcome
    return totals, crossings


def _pair_estimate(pairs, codes, labels, strata):
    ends, layers, bins, outcomes = [], [], [], []
    excluded = Counter()
    for l, layer in enumerate(LAYERS):
        for pair in sorted(pairs[layer]):
            s = codes[pair]
            if s is None:
                excluded[layer] += 1
                continue
            ends.append(pair)
            layers.append(l)
            bins.append(s)
            outcomes.append(labels[pair[0]] != labels[pair[1]])
    l = np.array(layers, dtype=np.intp)
    s = np.array(bins, dtype=np.intp)
    y = np.asarray(outcomes, dtype=float)
    shape = (2, len(strata))
    cells = l * len(strata) + s
    totals = np.bincount(cells, minlength=2 * len(strata)).reshape(shape)
    crossings = np.bincount(cells, weights=y, minlength=2 * len(strata)).reshape(shape)
    result = kitagawa(totals, crossings, strata)
    result["unscored_pairs"] = {layer: excluded[layer] for layer in LAYERS}
    names = ["delta"]
    result["dyadic_ci95"] = dict.fromkeys(("delta", "composition", "within_stratum_rate"))
    if result["delta"] is None:
        return result
    # Row-weight derivatives of the conditional means and stratum proportions.
    # The same directed pair in two layers contributes two scores to the same dyad.
    n = totals.sum(axis=1)
    marginal = crossings.sum(axis=1) / n
    sign = 1 - 2 * l
    scores = [sign * (y - marginal[l]) / n[l]]
    if result["components_identified"]:
        weights = totals / n[:, None]
        rates = np.divide(crossings, totals, out=np.zeros(shape), where=totals > 0)
        average_rate, rate_gap = rates.mean(axis=0), rates[0] - rates[1]
        w_gap, average_weight = weights[0] - weights[1], weights.mean(axis=0)
        dc = (y - rates[l, s]) / totals[l, s]
        scores.append(sign * (average_rate[s] - (weights @ average_rate)[l]) / n[l] + .5 * w_gap[s] * dc)
        scores.append(.5 * (rate_gap[s] - (weights @ rate_gap)[l]) / n[l] + sign * average_weight[s] * dc)
        names.extend(("composition", "within_stratum_rate"))
    result["dyadic_ci95"].update(zip(names, dyadic_intervals(
        ends, np.column_stack(scores), [result[name] for name in names]), strict=True))
    return result


def _post_data(authors, actors, codes, labels):
    posts = {}
    for post, layers in actors.items():
        reactions = {}
        for layer, users in layers.items():
            reactions[layer] = [(codes[actor, authors[post]],
                                 labels is not None and labels[actor] != labels[authors[post]])
                                for actor in sorted(users) if codes[actor, authors[post]] is not None]
        posts[post] = reactions
    return posts


def _post_estimates(posts, strata, pooled):
    matched = {post: layers for post, layers in posts.items() if all(layers.get(layer) for layer in LAYERS)}
    results = {"actor_author_pairs": pooled}
    for name, frame, equal in (("actor_once_per_post", posts, False),
                               ("actor_once_per_shared_post", matched, False),
                               ("equal_weight_within_post", matched, True)):
        observations = (
            (l, s, y, 1 / len(reactions) if equal else 1)
            for post in frame.values() for l, layer in enumerate(LAYERS)
            for reactions in (post.get(layer, ()),) for s, y in reactions
        )
        results[name] = kitagawa(*_totals(observations, strata), strata)
    return {"matched_posts": len(matched), "equal_weight_post_denominator": len(matched), "estimates": results}


def _strict_post_support(posts, authors, strata):
    eligible = []
    for post, layers in posts.items():
        counts = [Counter(s for s, _ in layers.get(layer, ())) for layer in LAYERS]
        if all(count[i] >= 2 for count in counts for i in range(len(strata))):
            eligible.append(post)
    return {"posts": len(eligible), "authors": len({authors[post] for post in eligible}), "minimum_per_cell": 2}


def decompose(edges, labels, proximity, *, bootstrap_rng=None, draws=999):
    pairs = {layer: distinct_pairs(edges[layer]) for layer in LAYERS}
    authors, actors = post_reactions(edges)
    eligible_posts = sum(all(layer in layers for layer in LAYERS) for layers in actors.values())
    variants = {}
    for i, (field, strata) in enumerate(STRATA.items()):
        codes = {pair: None if values[i] is None else strata.index(values[i]) for pair, values in proximity.items()}
        pooled = _pair_estimate(pairs, codes, labels, strata)
        posts = _post_data(authors, actors, codes, labels)
        ladder = _post_estimates(posts, strata, pooled)
        ladder["labelled_matched_posts_before_follow_scoring"] = eligible_posts
        variant = {"pooled_directed_pairs": pooled, "same_post_ladder": ladder}
        if field == PRIMARY:
            variant["strict_same_post_supporting"] = _strict_post_support(posts, authors, strata)
            outcome = lambda record: record[1]
            variant["same_post_secondary_crossing"] = _post_gap(posts, "quote", "repost", outcome)
            if bootstrap_rng is not None:
                for left, right, estimate in (
                    ("reply", "repost", ladder["estimates"]["equal_weight_within_post"]),
                    ("quote", "repost", variant["same_post_secondary_crossing"]),
                ):
                    differences = [(authors[post], difference) for post, difference
                                   in _post_differences(posts, left, right, outcome)]
                    estimate.update(same_post_inference(differences, draws, bootstrap_rng, include_account_ids=False))
        variants[field] = variant
    return variants


def _post_gap(posts, left, right, outcome):
    rates = {layer: [] for layer in (left, right)}
    for layers in posts.values():
        if layers.get(left) and layers.get(right):
            for layer in rates:
                reactions = layers[layer]
                rates[layer].append(sum(outcome(reaction) for reaction in reactions) / len(reactions))
    n = len(rates[left])
    shares = {layer: share(sum(values), n) for layer, values in rates.items()}
    return {"posts": n, "layers": shares, "difference": shares[left] - shares[right] if n else None}


def _post_differences(posts, left, right, outcome):
    for post, layers in posts.items():
        if layers.get(left) and layers.get(right):
            a, b = layers[left], layers[right]
            yield post, sum(map(outcome, a)) / len(a) - sum(map(outcome, b)) / len(b)


def follow_only(edges, proximity):
    """Estimate same-post overlap and low-overlap contact with no stance inputs."""
    codes = {pair: None if stratum is None else int(stratum == "far")
             for pair, (stratum, _) in proximity.items()}
    endpoints, modes, outcomes = [], [], []
    coverage = {}
    for l, layer in enumerate((*LAYERS, "quote")):
        pairs = sorted(distinct_pairs(edges[layer]))
        scorable = [pair for pair in pairs if codes[pair] is not None]
        far_count = sum(codes[pair] for pair in scorable)
        if layer in LAYERS:
            endpoints.extend(scorable)
            modes.extend([l] * len(scorable))
            outcomes.extend(codes[pair] for pair in scorable)
        coverage[layer] = {"pairs": len(pairs), "scorable_pairs": len(scorable),
                           "far_pairs": far_count, "far_share": share(far_count, len(scorable))}
    rates = [coverage[layer]["far_share"] for layer in LAYERS]
    delta = ci = None
    if all(rate is not None for rate in rates):
        delta = rates[0] - rates[1]
        totals = [coverage[layer]["scorable_pairs"] for layer in LAYERS]
        group = np.asarray(modes)
        scores = (1 - 2 * group) * (np.asarray(outcomes) - np.asarray(rates)[group]) / np.asarray(totals)[group]
        ci = dyadic_intervals(endpoints, scores[:, None], [delta])[0]
    result = {"layers": coverage, "reply_minus_repost_far_share": delta, "dyadic_ci95": ci}
    authors, actors = post_reactions(edges)
    posts = _post_data(authors, actors, codes, None)
    percentiles = _post_data(authors, actors, {pair: values[1] for pair, values in proximity.items()}, None)
    result["same_post_contrasts"] = {
        contrast_name(left, right): {
            "mean_overlap_percentile": _post_gap(percentiles, left, right, lambda record: record[0]),
            "far_share": _post_gap(posts, left, right, lambda record: record[0]),
        } for left, right in CONTRASTS
    }
    return result
