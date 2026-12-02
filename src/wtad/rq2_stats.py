"""Pre-adjudication agreement and finite-frame RQ2 estimates."""

from functools import lru_cache

import numpy as np
from scipy.stats import hypergeom

from .agreement import agreement_report, kappa_interval, paired_kappa_draws
from .rq2 import CELLS, CROSS_CELLS, SEED, VARIABLES, WITHIN_CELLS
from .stance_sheets import seed_for

BOOTSTRAP_DRAWS = 2000
OUTCOMES = VARIABLES | {"recovery_status": ("recovered", "missing"),
                        "actor_text_status": ("recovered", "missing")}


def agreement(pairs, topic):
    """Summarise pre-adjudication agreement by variable."""
    result = {}
    for variable, labels in VARIABLES.items():
        indices = {label: i for i, label in enumerate(labels)}
        matrix = np.zeros((len(labels), len(labels)), dtype=int)
        for first, second in pairs:
            matrix[indices[first[variable]], indices[second[variable]]] += 1
        def bootstrap():
            rng = np.random.default_rng(seed_for(SEED, topic, variable, "kappa"))
            return kappa_interval(matrix, paired_kappa_draws(matrix, BOOTSTRAP_DRAWS, rng))

        measured = agreement_report(matrix, labels, bootstrap)
        measured["raw_agreement"].update(agreed=int(matrix.trace()), paired=len(pairs))
        result[variable] = {
            "labels": list(labels), "confusion_matrix": matrix.tolist(),
            **measured,
        }
    return result


def _first_true(low, high, predicate):
    while low < high:
        midpoint = (low + high) // 2
        if predicate(midpoint):
            high = midpoint
        else:
            low = midpoint + 1
    return low


@lru_cache(maxsize=4096)
def count_interval(population, drawn, hits, alpha):
    """Invert equal-tailed hypergeometric tests for the finite total of a binary outcome."""
    if population == drawn:
        return hits, hits
    low, high = hits, population - drawn + hits
    lower = _first_true(low, high, lambda count: hypergeom.sf(hits - 1, population, count, drawn) >= alpha / 2)
    # Search one past the largest feasible total to represent no rejection on the upper tail.
    upper = _first_true(low, high + 1, lambda count: hypergeom.cdf(hits, population, count, drawn) < alpha / 2)
    return lower, upper - 1


def _estimate(counts, hits, cells, *, alpha):
    active = [cell for cell in cells if counts[cell]["population"]]
    population = sum(counts[cell]["population"] for cell in active)
    drawn = sum(counts[cell]["drawn"] for cell in active)
    noncensus = sum(not counts[cell]["census"] for cell in active)
    total = sum(hits[cell] / counts[cell]["inclusion_probability"] for cell in active)
    bounds = [count_interval(counts[cell]["population"], counts[cell]["drawn"], hits[cell],
                             alpha / max(1, noncensus)) for cell in active]
    return {"population": population, "sample_size": drawn, "sample_hits": sum(hits[cell] for cell in active),
            "weighted_hits": total, "estimate": total / population if population else None,
            "ci_95": [sum(bound[i] for bound in bounds) / population for i in (0, 1)] if population else None}


def statistics(manifest, harry, pairs):
    counts = manifest["cells"]
    by_cell = {cell: [row for row in harry if row["cell"] == cell] for cell in CELLS}
    for cell, rows in by_cell.items():
        if (len(rows) != counts[cell]["drawn"] or any(float(row["inclusion_probability"]) !=
                counts[cell]["inclusion_probability"] for row in rows)):
            raise ValueError("The RQ2 event keys differ from their recorded sampling design")
    estimates = {name: {} for name in (*CELLS, "overall", "cross_side", "within_side", "cross_minus_within")}
    groups = {cell: (cell,) for cell in CELLS} | {
        "overall": CELLS, "cross_side": CROSS_CELLS, "within_side": WITHIN_CELLS,
    }
    for variable, categories in OUTCOMES.items():
        for result in estimates.values():
            result[variable] = {}
        for category in categories:
            hits = {cell: sum(row[variable] == category for row in rows) for cell, rows in by_cell.items()}
            for group, cells in groups.items():
                estimates[group][variable][category] = _estimate(counts, hits, cells, alpha=.05)
            cross, within = (estimates[group][variable][category]["estimate"]
                             for group in ("cross_side", "within_side"))
            contrast = {"estimate": None, "ci_95": None}
            if cross is not None and within is not None:
                # Simultaneous coverage across the two groups. Marginal pooled intervals above have 95% coverage.
                cx = _estimate(counts, hits, CROSS_CELLS, alpha=.025)["ci_95"]
                wi = _estimate(counts, hits, WITHIN_CELLS, alpha=.025)["ci_95"]
                contrast = {"estimate": cross - within, "ci_95": [cx[0] - wi[1], cx[1] - wi[0]]}
            estimates["cross_minus_within"][variable][category] = contrast
    return {
        "topic": manifest["topic"], "label_stage": "pre_adjudication", "primary_coder": "harry",
        "teammate_mode": manifest["teammate_mode"], "paired_rows": len(pairs), "sampling": counts,
        "methods": {"agreement": "Unweighted agreement. Use paired-row BCa intervals for eligible kappa "
                                 "or Wilson intervals for raw and category-specific agreement in sparse tables.",
                    "proportions": "Inverse-probability weighted finite-frame rates from Harry's full sample",
                    "intervals": "Exact hypergeometric cell intervals, combined with Bonferroni bounds for pools "
                                 "and cross-minus-within differences, per category"},
        "agreement": agreement(pairs, manifest["topic"]),
        "estimates": {"by_cell": {cell: estimates.pop(cell) for cell in CELLS}, **estimates},
    }
