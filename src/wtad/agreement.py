"""Agreement measures for paired categorical labels."""

import math

import numpy as np
from scipy.special import ndtr, ndtri

MINIMUM_CATEGORY_COUNT = 10


def measure(numerator, denominator):
    return {"estimate": float(numerator / denominator) if denominator else None,
            "numerator": float(numerator), "denominator": float(denominator)}


def wilson(rate, n):
    if not n:
        return None
    z = 1.959963984540054
    d = 1 + z**2 / n
    center = (rate + z**2 / (2 * n)) / d
    radius = z * math.sqrt(rate * (1 - rate) / n + z**2 / (4 * n**2)) / d
    return [max(0., center - radius), min(1., center + radius)]


def kappa_values(matrices):
    """Cohen's kappa for one square confusion matrix or a batch of matrices."""
    total = matrices.sum(axis=(-2, -1))
    safe_total = np.where(total > 0, total, 1)
    agreement = matrices.trace(axis1=-2, axis2=-1) / safe_total
    rows = matrices.sum(axis=-1) / safe_total[..., None]
    columns = matrices.sum(axis=-2) / safe_total[..., None]
    chance = (rows * columns).sum(axis=-1)
    return np.divide(agreement - chance, 1 - chance, out=np.full(total.shape, np.nan),
                     where=(total > 0) & (chance < 1 - 1e-15))


def kappa(matrix):
    estimate = kappa_values(matrix).item()
    return estimate if math.isfinite(estimate) else None


def paired_kappa_draws(matrix, draws, rng):
    counts = rng.multinomial(int(matrix.sum()), matrix.ravel() / matrix.sum(), size=draws)
    return kappa_values(counts.reshape(-1, *matrix.shape))


def _jackknife_cells(counts):
    """Group identical leave-one-pair-out tables and count their occurrences."""
    cells = np.flatnonzero(counts)
    frequencies = counts.ravel()[cells]
    removed = np.repeat(counts[None, ...], len(cells), axis=0)
    removed.reshape(len(cells), counts.size)[np.arange(len(cells)), cells] -= 1
    return removed, frequencies


def kappa_bca_bounds(matrix, defined, *, sampled_strata=None):
    """Use paired BCa, with a within-stratum jackknife for weighted samples."""
    estimate = kappa(matrix)
    if not defined.size or estimate is None:
        return None
    rank = ((defined < estimate).sum() + (defined <= estimate).sum()) / (2 * len(defined))
    if not 0 < rank < 1:
        return None

    sum_squared = sum_cubed = 0.
    if sampled_strata is None:
        removed, frequencies = _jackknife_cells(matrix)
        leave_one_out = kappa_values(removed)
        centered = np.average(leave_one_out, weights=frequencies) - leave_one_out
        sum_squared = np.dot(frequencies, centered**2)
        sum_cubed = np.dot(frequencies, centered**3)
    else:
        for counts, weight in sampled_strata:
            size = counts.sum()
            if size <= 1:
                continue  # This stratum contributes a fixed pair to every bootstrap draw.
            removed, frequencies = _jackknife_cells(counts)
            # Reweight the surviving pairs to keep the stratum's total weight fixed.
            leave_one_out = kappa_values(matrix - weight * counts + (weight * size / (size - 1)) * removed)
            centered = (np.average(leave_one_out, weights=frequencies) - leave_one_out) * ((size - 1) / size)
            sum_squared += np.dot(frequencies, centered**2)
            sum_cubed += np.dot(frequencies, centered**3)
    if not sum_squared > 0:
        return None
    acceleration = sum_cubed / (6 * sum_squared**1.5)
    z0 = ndtri(rank)
    z = z0 + ndtri([.025, .975])
    denominator = 1 - acceleration * z
    if not np.all(denominator > 0):
        return None
    return np.quantile(defined, ndtr(z0 + z / denominator)).tolist()


def kappa_interval(matrix, estimates, *, sampled_strata=None):
    defined = estimates[np.isfinite(estimates)]
    return {"bootstrap_95": kappa_bca_bounds(matrix, defined, sampled_strata=sampled_strata),
            "bootstrap_method": "bca", "bootstrap_draws": len(estimates), "defined_draws": len(defined)}


def _both_ratings_rate(rate):
    return 2 * rate / (1 + rate)


def wilson_agreement(matrix, *, squared_weights=None):
    """Use paired items for Wilson intervals, with Kish counts for weighted tables."""
    total = matrix.sum()
    squared = matrix if squared_weights is None else squared_weights
    raw = measure(matrix.trace(), total)
    raw["wilson_95"] = wilson(raw["estimate"], total**2 / squared.sum() if total else 0)
    specific = []
    for index, both in enumerate(matrix.diagonal()):
        margins = matrix[index, :].sum() + matrix[:, index].sum()
        # Count each item with at least one assignment once, then transform the
        # Wilson bounds for both / either to the specific-agreement scale.
        either = margins - both
        sum_squared = squared[index, :].sum() + squared[:, index].sum() - squared[index, index]
        interval = wilson(both / either, either**2 / sum_squared) if either else None
        specific.append(measure(2 * both, margins) | {
            "wilson_95": [_both_ratings_rate(bound) for bound in interval] if interval else None,
        })
    return raw, specific


def agreement_report(counts, labels, bootstrap, *, matrix=None, squared_weights=None, coder_roles):
    """Check unweighted coder marginals before computing any kappa estimate or draws."""
    matrix = counts if matrix is None else matrix
    marginals = (counts.sum(axis=1), counts.sum(axis=0))
    prevalence = {coder: {label: measure(count, counts.sum()) for label, count in zip(labels, margin, strict=True)}
                  for coder, margin in zip(coder_roles, marginals, strict=True)}
    triggers = {coder: {label: row for label, row in values.items() if row["numerator"] < MINIMUM_CATEGORY_COUNT}
                for coder, values in prevalence.items()}
    sparse = any(triggers.values())
    report = {"raw_agreement": measure(matrix.trace(), matrix.sum()),
              "kappa_reporting": {"status": "suppressed_sparse" if sparse else "reported",
                                  "minimum_category_count_per_coder": MINIMUM_CATEGORY_COUNT,
                                  "coder_prevalence": prevalence, "triggering_prevalence": triggers}}
    if sparse:
        raw, specific = wilson_agreement(matrix, squared_weights=squared_weights)
        return report | {"raw_agreement": raw, "specific_agreement": dict(zip(labels, specific, strict=True)),
                         "cohens_kappa": {"estimate": None, **kappa_interval(matrix, np.empty(0))}}
    return report | {"cohens_kappa": {"estimate": kappa(matrix), **bootstrap()}}
