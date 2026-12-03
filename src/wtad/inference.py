"""Pooled RQ1 inference, resampling and label-error sensitivity."""

from collections import defaultdict
from dataclasses import dataclass
from math import isfinite, sqrt

import numpy as np
from scipy.stats import t

from .rq1 import CONTRASTS, LAYERS, SIDES, contrast_name, distinct_pairs, post_reactions


def _group_sums(scores, groups, size):
    return np.column_stack([
        np.bincount(groups, weights=column, minlength=size) for column in scores.T
    ])


def dyadic_meat(endpoints, scores):
    """Compute the unscaled meat in Aronow, Samii & Assenova (2015), eq. (3).

    With observation scores s_i = x_i * residual_i, define S_v as the sum
    of scores of all observations incident to node v, in either role.
    Expanding sum_v S_v S_v' gives each ordered score product a weight
    equal to the number of shared endpoints. For each unordered dyad d,
    define D_d as the sum of scores of all observations on that dyad.
    Subtract sum_d D_d D_d': this removes one copy for all observations
    sharing both endpoints, including their own diagonal products, reverse
    directions and the same pair in different layers. The resulting
    weight is one for any overlap and zero for disjoint observations.
    This is the two-endpoint form of Proposition 2. Grouping by sorting
    uses O(n log n) time and O(n) space for a fixed number of regressors.
    """
    endpoints = np.asarray(endpoints)
    scores = np.asarray(scores, dtype=float)
    if scores.ndim != 2 or endpoints.shape != (len(scores), 2):
        raise ValueError("Supply one pair of endpoints and one score row per observation")
    if np.any(endpoints[:, 0] == endpoints[:, 1]):
        raise ValueError("Dyadic covariance requires distinct endpoints")
    if not len(scores):
        return np.zeros((scores.shape[1], scores.shape[1]))
    nodes, positions = np.unique(endpoints, return_inverse=True)
    actor, target = positions.reshape(-1, 2).T
    size = len(nodes)
    incident = _group_sums(scores, actor, size) + _group_sums(scores, target, size)
    low, high = np.minimum(actor, target), np.maximum(actor, target)
    if size <= 3_037_000_499:
        keys = low * size + high
    else:
        keys = np.rec.fromarrays((low, high), names=("first", "second"))
    dyads, groups = np.unique(keys, return_inverse=True)
    by_dyad = _group_sums(scores, groups, len(dyads))
    return incident.T @ incident - by_dyad.T @ by_dyad


def dyadic_covariance(endpoints, scores, bread, *, finite_sample=True):
    """Sandwich eq. (3), with optional Carlson et al. Table A.5 scaling.

    Aronow et al. use unadjusted components in Proposition 2. Apply the
    published follow-up's G/(G-1) multiplier once to the full covariance,
    where G is the number of observed nodes across roles.
    See https://doi.org/10.1093/pan/mpv018 and https://doi.org/10.1017/pan.2023.26.
    """
    meat = dyadic_meat(endpoints, scores)
    bread = np.asarray(bread)
    covariance = bread @ meat @ bread.T
    if finite_sample:
        nodes = np.unique(endpoints).size
        if nodes < 2:
            return np.full_like(covariance, np.nan)
        covariance *= nodes / (nodes - 1)
    return covariance


def dyadic_intervals(endpoints, scores, estimates):
    """Use delta-method influence scores already scaled by their denominators."""
    nodes = np.unique(endpoints).size
    if nodes < 2:
        return [None] * len(estimates)
    covariance = dyadic_covariance(endpoints, scores, np.eye(len(estimates)))
    critical = t.ppf(.975, nodes - 1)
    return [[float(value - critical * sqrt(variance)), float(value + critical * sqrt(variance))]
            if isfinite(variance) and variance >= 0 else None
            for value, variance in zip(estimates, covariance.diagonal(), strict=True)]


@dataclass(frozen=True)
class PooledFit:
    shares: np.ndarray
    counts: np.ndarray
    iid_covariance: np.ndarray
    dyadic_covariance: np.ndarray
    nodes: int

    def contrast(self, left, right):
        if not (self.counts[left] and self.counts[right]):
            return None
        return float(self.shares[left] - self.shares[right])


def fit_pooled(endpoints, layer_codes, crossing, *, layer_count=len(LAYERS)):
    """Fit the saturated LPM with one indicator per layer and no intercept.

    The normal equations are diagonal. Solving each by crossings / pairs
    gives the raw layer mean using the identical division. Subtracting
    the coefficients gives the raw share gap with no solver roundoff.
    Supply one row per directed pair or per event, according to the estimand.
    """
    endpoints = np.asarray(endpoints)
    if endpoints.shape == (0,):
        endpoints = endpoints.reshape(0, 2)
    layer_codes = np.asarray(layer_codes, dtype=np.intp)
    crossing = np.asarray(crossing, dtype=float)
    if crossing.ndim != 1 or layer_codes.shape != crossing.shape or endpoints.shape != (len(crossing), 2):
        raise ValueError("Supply one layer and crossing outcome per directed observation")
    if np.any((layer_codes < 0) | (layer_codes >= layer_count)) or not np.isin(crossing, (0, 1)).all():
        raise ValueError("Require valid layer codes and binary crossing outcomes")
    counts = np.bincount(layer_codes, minlength=layer_count)
    totals = np.bincount(layer_codes, weights=crossing, minlength=layer_count)
    inverse = np.divide(1, counts, out=np.zeros(layer_count), where=counts > 0)
    means = np.divide(totals, counts, out=np.full(layer_count, np.nan), where=counts > 0)
    design = layer_codes[:, None] == np.arange(layer_count)
    residuals = crossing - means[layer_codes]
    scores = design * residuals[:, None]
    rank = int((counts > 0).sum())
    n = len(crossing)
    nodes = np.unique(endpoints).size
    iid = np.diag(inverse * (residuals @ residuals) / (n - rank)) if n > rank else np.full(
        (layer_count, layer_count), np.nan
    )
    dyadic = dyadic_covariance(endpoints, scores, np.diag(inverse))
    for covariance in (iid, dyadic):
        covariance[counts == 0, :] = np.nan
        covariance[:, counts == 0] = np.nan
    return PooledFit(means, counts, iid, dyadic, nodes)


def layer_observations(arcs_by_layer, labels, *, layers=LAYERS):
    rows = [(actor, target, i, labels[actor] != labels[target])
            for i, layer in enumerate(layers)
            for actor, target in arcs_by_layer[layer]]
    array = np.array(rows, dtype=np.int64).reshape(-1, 4)
    return array[:, :2], array[:, 2], array[:, 3]


def pair_observations(by_layer, labels):
    return layer_observations({layer: sorted(distinct_pairs(by_layer[layer])) for layer in LAYERS}, labels)


def contrast_se(covariance, left, right):
    variance = (covariance[left, left] + covariance[right, right]
                - 2 * covariance[left, right])
    return sqrt(variance) if isfinite(variance) and variance >= 0 else None


def holm_adjust(p_values):
    """Step-down adjustment over the prespecified family, including unavailable tests."""
    size = len(p_values)
    adjusted = dict.fromkeys(p_values)
    ordered = sorted((p, key) for key, p in p_values.items() if p is not None)
    previous = 0.0
    for rank, (p, key) in enumerate(ordered):
        if not 0 <= p <= 1:
            raise ValueError("p-values must lie in [0, 1]")
        previous = min(1.0, max(previous, (size - rank) * p))
        adjusted[key] = previous
    return adjusted


def sesoi_verdict(interval_pp, sesoi_pp, *, measurement_adequate):
    """Classify an interval against the prespecified equivalence bounds.

    The primary classification uses a 95% interval, which requires stronger
    evidence of equivalence than TOST at alpha 0.05. The 90% interval used by
    TOST is reported as a secondary classification with the same bounds.
    """
    if not isfinite(sesoi_pp) or sesoi_pp <= 0:
        raise ValueError("SESOI must be positive and finite")
    if not measurement_adequate or interval_pp is None:
        return "unresolved_measurement_problem"
    low, high = interval_pp
    if not (isfinite(low) and isfinite(high) and low <= high):
        raise ValueError("Interval must have finite and ordered bounds")
    if -sesoi_pp < low <= high < sesoi_pp:
        return "precise_gap_under_sesoi"
    return "interval_includes_meaningful_effects"


def pooled_contrast(fit, left, right, sesoi_pp, *, measurement_adequate):
    """Report one dyadic sandwich contrast with t intervals on G-1 degrees of freedom."""
    df = fit.nodes - 1
    effect = fit.contrast(left, right)
    se = contrast_se(fit.dyadic_covariance, left, right)
    ci95 = ci90 = p = None
    if effect is not None and se is not None and se > 0 and df > 0:
        critical95, critical90 = t.ppf([0.975, 0.95], df).tolist()
        ci95 = [100 * (effect - critical95 * se), 100 * (effect + critical95 * se)]
        ci90 = [100 * (effect - critical90 * se), 100 * (effect + critical90 * se)]
        p = float(2 * t.sf(abs(effect) / se, df))
    return {
        "effect_pp": None if effect is None else 100 * effect,
        "dyadic_se_pp": None if se is None else 100 * se,
        "ci95_pp": ci95,
        "ci90_pp": ci90,
        "p": p,
        "sesoi_verdict": sesoi_verdict(ci95, sesoi_pp, measurement_adequate=measurement_adequate),
        "sesoi_verdict_90": sesoi_verdict(ci90, sesoi_pp, measurement_adequate=measurement_adequate),
        "interval_entirely_meaningful": (
            None if ci95 is None or not measurement_adequate
            else ci95[1] <= -sesoi_pp or ci95[0] >= sesoi_pp
        ),
    }


def pooled_contrasts(fit, sesoi_pp, *, measurement_adequate):
    result = {}
    for left, right in CONTRASTS:
        i, j = LAYERS.index(left), LAYERS.index(right)
        result[contrast_name(left, right)] = pooled_contrast(
            fit, i, j, sesoi_pp, measurement_adequate=measurement_adequate
        )
    for key, adjusted in holm_adjust({key: row["p"] for key, row in result.items()}).items():
        result[key]["holm_p"] = adjusted
    return result


def interval_summary(values, draws, *, scale=1):
    """Return a central percentile interval and count of defined draws."""
    values = np.asarray(values)
    valid = values[np.isfinite(values)]
    return {
        "draws": draws,
        "defined_draws": len(valid),
        "median": float(np.median(valid) * scale) if len(valid) else None,
        "interval95": (np.quantile(valid, [0.025, 0.975]) * scale).tolist() if len(valid) else None,
    }


def _bootstrap_totals(numerators, denominators, draws, rng):
    """Apply a single multinomial resample of clusters to all columns."""
    clusters = len(numerators)
    result = np.full((draws, numerators.shape[1]), np.nan)
    if clusters < 2:
        return result
    probabilities = np.full(clusters, 1 / clusters)
    for start in range(0, draws, 64):
        stop = min(draws, start + 64)
        weights = rng.multinomial(clusters, probabilities, size=stop - start)
        num = np.einsum("ij,jk->ik", weights, numerators, dtype=float)
        den = np.einsum("ij,jk->ik", weights, denominators, dtype=float)
        np.divide(num, den, out=result[start:stop], where=den > 0)
    return result


def cluster_share_draws(cluster_ids, layer_codes, crossing, draws, rng, *, layer_count=len(LAYERS)):
    """Resample observed actor or target clusters once per draw across layers."""
    clusters, groups = np.unique(cluster_ids, return_inverse=True)
    index = groups * layer_count + layer_codes
    shape = (len(clusters), layer_count)
    totals = np.bincount(index, minlength=len(clusters) * layer_count).reshape(shape)
    cross = np.bincount(index, weights=crossing, minlength=totals.size).reshape(shape)
    return _bootstrap_totals(cross, totals, draws, rng)


def cluster_bootstraps(endpoints, layer_codes, crossing, draws, rng):
    result = {}
    for role, ids in zip(("actor", "target"), endpoints.T, strict=True):
        shares = cluster_share_draws(ids, layer_codes, crossing, draws, rng)
        result[role] = {
            "clusters": int(np.unique(ids).size),
            "contrasts_pp": {
                contrast_name(a, b): interval_summary(
                    shares[:, LAYERS.index(a)] - shares[:, LAYERS.index(b)], draws, scale=100
                )
                for a, b in CONTRASTS
            },
        }
    return result


def same_post_inference(post_differences, draws, rng, *, include_account_ids=True):
    """Resample whole target-author blocks of already matched post differences."""
    by_author = defaultdict(list)
    for author, value in post_differences:
        by_author[author].append(value)
    authors = sorted(by_author)
    sums = np.array([sum(by_author[a]) for a in authors]).reshape(-1, 1)
    posts = np.array([len(by_author[a]) for a in authors]).reshape(-1, 1)
    full = sum(value for _, value in post_differences)
    total = len(post_differences)
    sample = _bootstrap_totals(sums, posts, draws, rng)[:, 0]
    influence = []
    for author, subtotal, count in zip(authors, sums.ravel(), posts.ravel(), strict=True):
        remaining = total - int(count)
        estimate = float((full - subtotal) / remaining) if remaining else None
        influence.append({
            **({"target_author": author} if include_account_ids else {}),
            "posts_removed": int(count),
            "posts_remaining": remaining,
            "effect_without_author_pp": None if estimate is None else 100 * estimate,
            "change_from_full_pp": None if estimate is None else 100 * (estimate - full / total),
        })
    if not include_account_ids:
        # Sort by effect so the public ordering does not depend on private IDs.
        influence.sort(key=lambda record: (record["posts_remaining"], record["effect_without_author_pp"] or 0))
    return {
        "target_authors": len(authors),
        "author_bootstrap_pp": interval_summary(sample, draws, scale=100),
        "leave_one_target_author_out": influence,
    }


def label_error_sensitivity(by_layer, labels, held_out, draws, rng):
    """Propagate held-out A/B classification error through a fixed eligible sample.

    For each assigned side, held_out[side] gives (wrong, correct) among
    held-out accounts of that assigned side and known binary true side.
    Each rate has an independent Beta(1 + wrong, 1 + correct) posterior.
    Sample both rates per draw, then flip each account at most once and
    reuse the sampled label across endpoints, posts and layers.
    """
    posterior = {}
    for side in SIDES:
        wrong, correct = held_out[side]
        if any(type(count) is not int or count < 0 for count in (wrong, correct)) or not (wrong + correct):
            raise ValueError(f"Require nonnegative held-out counts with positive total for {side}")
        posterior[side] = {"alpha": wrong + 1, "beta": correct + 1, "wrong": wrong, "correct": correct}
    parameters = list(posterior.values())
    rates = rng.beta([p["alpha"] for p in parameters], [p["beta"] for p in parameters],
                     size=(draws, len(SIDES)))
    nodes = sorted({node for edges in by_layer.values() for e in edges for node in (e.actor, e.target)})
    positions = {node: index for index, node in enumerate(nodes)}
    observed = np.array([SIDES.index(labels[node]) for node in nodes], dtype=np.intp)

    def endpoint_positions(pairs):
        return np.array([(positions[a], positions[b]) for a, b in pairs], dtype=np.intp).reshape(-1, 2).T

    units = {
        "pairs": {layer: endpoint_positions(distinct_pairs(by_layer[layer])) for layer in LAYERS},
        "events": {layer: endpoint_positions((e.actor, e.target) for e in by_layer[layer]) for layer in LAYERS},
    }
    authors, reactions = post_reactions(by_layer)
    matched = {}
    for scope in ("pairwise", "all_three"):
        for a, b in CONTRASTS:
            posts = [post for post, layers in reactions.items()
                     if a in layers and b in layers and (scope == "pairwise" or len(layers) == len(LAYERS))]
            key = (scope, contrast_name(a, b))
            matched[key] = {}
            if posts:
                for layer in (a, b):
                    pairs, weights = [], []
                    for post in posts:
                        users = reactions[post][layer]
                        pairs.extend((user, authors[post]) for user in users)
                        weights.extend([1 / (len(users) * len(posts))] * len(users))
                    matched[key][layer] = (endpoint_positions(pairs), np.array(weights))
    shares = {unit: {layer: np.full(draws, np.nan) for layer in LAYERS} for unit in units}
    post_gaps = {key: np.full(draws, np.nan) for key in matched}
    for i, rate in enumerate(rates):
        labels_draw = observed ^ (rng.random(len(nodes)) < rate[observed])
        for unit, layers in units.items():
            for layer, (actors, targets) in layers.items():
                if actors.size:
                    shares[unit][layer][i] = (labels_draw[actors] != labels_draw[targets]).mean()
        for key, layers in matched.items():
            if layers:
                a, b = [(labels_draw[actors] != labels_draw[targets]) @ weights
                        for (actors, targets), weights in layers.values()]
                post_gaps[key][i] = a - b
    return {
        "held_out_posteriors_by_assigned_side": posterior,
        "cross_shares": {
            unit: {layer: interval_summary(samples, draws) for layer, samples in layers.items()}
            for unit, layers in shares.items()
        },
        "contrasts_pp": {
            unit: {contrast_name(a, b): interval_summary(layers[a] - layers[b], draws, scale=100)
                   for a, b in CONTRASTS}
            for unit, layers in shares.items()
        },
        "same_post_contrasts_pp": {
            scope: {contrast_name(a, b): interval_summary(post_gaps[scope, contrast_name(a, b)], draws, scale=100)
                    for a, b in CONTRASTS}
            for scope in ("pairwise", "all_three")
        },
    }
