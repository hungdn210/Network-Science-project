"""Monte Carlo bias and interval coverage for paired coder labels."""

import numpy as np
from scipy.stats import beta

from .agreement import MINIMUM_CATEGORY_COUNT, kappa, kappa_bca_bounds, kappa_values, paired_kappa_draws, wilson_agreement
from .config import PROJECT_ROOT
from .pass1_state import write_json

SEED = 20261213
CANDIDATE_CUTOFFS = (0, 5, 6, 7, 8, 9, 10, 12, 15)
SCENARIOS = (
    ("rq2_position", (.37, .29, .14, .12, .08), .65, (80, 160)),
    ("rq2_hostility", (.16, .76, .08), .70, (80, 160)),
    ("rq2_context", (.82, .18), .70, (80, 160)),
    ("rq2_context_sparse", (.99, .01), .65, (80, 160)),
    ("stance_heldout", (.33, .20, .12, .17, .18), .65, (200,)),
)
UNDERCOVERAGE_CASES = (("rq2_position", 80), ("rq2_hostility", 80))


def _exact_bounds(matrices, n):
    """Project simultaneous binomial bounds onto kappa under IID paired sampling."""
    labels = matrices.shape[-1]
    agreement = matrices.trace(axis1=-2, axis2=-1)
    counts = np.column_stack((agreement, matrices.sum(axis=2), matrices.sum(axis=1)))
    # One agreement probability and two sets of marginal probabilities.
    tail = .05 / (2 * (1 + 2 * labels))
    lower = beta.ppf(tail, counts, n - counts + 1)
    upper = beta.ppf(1 - tail, counts + 1, n - counts)
    lower[counts == 0], upper[counts == n] = 0., 1.
    chance_low = (lower[:, 1:labels + 1] * lower[:, labels + 1:]).sum(axis=1)
    chance_high = (upper[:, 1:labels + 1] * upper[:, labels + 1:]).sum(axis=1)
    # Kappa increases with observed agreement and decreases with chance agreement.
    lo = np.divide(lower[:, 0] - chance_high, 1 - chance_high,
                   out=-np.ones(len(matrices)), where=chance_high < 1)
    hi = (upper[:, 0] - chance_low) / (1 - chance_low)
    return np.column_stack((np.maximum(-1, lo), np.minimum(1, hi)))


def _coverage(intervals, population, replications):
    valid = intervals[np.isfinite(intervals).all(axis=1)]
    inside = int(((valid[:, 0] <= population) & (population <= valid[:, 1])).sum())
    coverage = inside / replications if replications else None
    return {"replications": replications, "defined_intervals": len(valid), "covered": inside, "coverage": coverage,
            "coverage_mc_se": float(np.sqrt(coverage * (1 - coverage) / replications)) if replications else None,
            "coverage_given_defined": inside / len(valid) if len(valid) else None,
            "mean_width_given_defined": float(np.diff(valid).mean()) if len(valid) else None}


def _bootstrap_intervals(matrix, bootstrap_draws, rng, percentile, bca, i):
    draws = paired_kappa_draws(matrix, bootstrap_draws, rng)
    defined = draws[np.isfinite(draws)]
    if defined.size:
        percentile[i] = np.quantile(defined, [.025, .975])
        bounds = kappa_bca_bounds(matrix, defined)
        if bounds is not None:
            bca[i] = bounds


def _undercoverage_followup(confirmation, *, replications=200_000, bootstrap_draws=2000, seed=SEED + 2):
    rng = np.random.default_rng(seed)
    rows = []
    for scenario, n in UNDERCOVERAGE_CASES:
        confirmed = next(row for row in confirmation["rows"] if (row["scenario"], row["sample_size"]) == (scenario, n))
        model = np.asarray(confirmed["joint_label_probabilities"])
        population = confirmed["population_kappa"]
        counts = rng.multinomial(n, model.ravel(), size=replications).reshape(-1, *model.shape)
        minimum = np.minimum(counts.sum(axis=1).min(axis=1), counts.sum(axis=2).min(axis=1))
        eligible = minimum >= MINIMUM_CATEGORY_COUNT
        stricter = minimum[eligible] >= 15
        percentile, bca = (np.full((eligible.sum(), 2), np.nan) for _ in range(2))
        for i, matrix in enumerate(counts[eligible]):
            _bootstrap_intervals(matrix, bootstrap_draws, rng, percentile, bca, i)
        rows.append({"scenario": scenario, "sample_size": n, "population_kappa": population,
                     "confirmation_percentile_m10": confirmed["paired_percentile_by_minimum_category_count"]["10"],
                     "confirmation_percentile_m15": confirmed["paired_percentile_by_minimum_category_count"]["15"],
                     "confirmation_bca_m10": confirmed["paired_bca_at_minimum_category_count"],
                     "followup_percentile_m10": _coverage(percentile, population, int(eligible.sum())),
                     "followup_percentile_m15": _coverage(percentile[stricter], population, int(stricter.sum())),
                     "followup_bca_m10": _coverage(bca, population, int(eligible.sum()))})
    return {"seed": seed, "replications_per_row": replications, "bootstrap_draws_per_eligible_row": bootstrap_draws,
            "coverage_target": .93, "rows": rows}


def _fallback_coverage(model, counts):
    population_raw, population_specific = wilson_agreement(model)
    names = ("raw_agreement", "negative_specific_agreement", "positive_specific_agreement")
    intervals = np.full((len(counts), len(names), 2), np.nan)
    for i, matrix in enumerate(counts):
        raw, specific = wilson_agreement(matrix)
        for j, result in enumerate((raw, *specific)):
            if result["wilson_95"] is not None:
                intervals[i, j] = result["wilson_95"]
    return {name: {"population_agreement": result["estimate"],
                   **_coverage(intervals[:, j], result["estimate"], len(counts))}
            for j, (name, result) in enumerate(zip(names, (population_raw, *population_specific), strict=True))}


def validate_kappa(*, replications=1000, bootstrap_draws=2000, seed=SEED):
    rng = np.random.default_rng(seed)
    rows = []
    for scenario, prevalence, planted, sizes in SCENARIOS:
        # Each random pair shares a categorical draw with probability k, or draws both labels independently.
        model = planted * np.diag(prevalence) + (1 - planted) * np.outer(prevalence, prevalence)
        population = kappa(model)
        for n in sizes:
            counts = rng.multinomial(n, model.ravel(), size=replications).reshape(-1, *model.shape)
            estimates = kappa_values(counts)
            defined = estimates[np.isfinite(estimates)]
            percentile, bca = (np.full((replications, 2), np.nan) for _ in range(2))
            for i, matrix in enumerate(counts):
                _bootstrap_intervals(matrix, bootstrap_draws, rng, percentile, bca, i)
            minimum_marginal = np.minimum(counts.sum(axis=1).min(axis=1), counts.sum(axis=2).min(axis=1))
            by_cutoff = {}
            for cutoff in CANDIDATE_CUTOFFS:
                eligible = minimum_marginal >= cutoff
                by_cutoff[str(cutoff)] = _coverage(percentile[eligible], population, int(eligible.sum()))
            eligible = minimum_marginal >= MINIMUM_CATEGORY_COUNT
            row = {
                "scenario": scenario, "sample_size": n, "population_kappa": population,
                "joint_label_probabilities": model.tolist(), "defined_estimates": len(defined),
                "mean_kappa": float(defined.mean()) if len(defined) else None,
                "bias_given_defined": float(defined.mean() - population) if len(defined) else None,
                "bias_mc_se": float(defined.std(ddof=1) / np.sqrt(len(defined))) if len(defined) > 1 else None,
                "paired_percentile": _coverage(percentile, population, replications),
                "paired_bca": _coverage(bca, population, replications),
                "projected_bonferroni_clopper_pearson": _coverage(_exact_bounds(counts, n), population, replications),
                "paired_percentile_by_minimum_category_count": by_cutoff,
                "paired_bca_at_minimum_category_count": _coverage(bca[eligible], population, int(eligible.sum())),
            }
            if scenario == "rq2_context_sparse":
                row["sparse_rule_wilson"] = _fallback_coverage(model, counts[minimum_marginal < MINIMUM_CATEGORY_COUNT])
            rows.append(row)
    return {
        "synthetic": True, "seed": seed, "replications_per_row": replications,
        "bootstrap_draws_per_replication": bootstrap_draws, "rows": rows,
        "design": "IID paired labels, with the stance case validating the unweighted held-out agreement.",
        "coverage_denominator": ("All replications in the relevant branch, including undefined intervals as misses. "
                                 "Conditional coverage among defined intervals is also reported."),
        "minimum_category_count_per_coder": MINIMUM_CATEGORY_COUNT,
        "recommendation": (
            "Report kappa with paired BCa bounds when both coders reach the registered count in every category. "
            "For other tables, report raw and category-specific agreement with Wilson intervals and show "
            "the triggering marginal counts and shares. Specific agreement is undefined if both coders omit the category."
        ),
    }


def run_validation(project=PROJECT_ROOT):
    from .results_manifest import generation_record

    result = validate_kappa()
    confirmation = validate_kappa(replications=10_000, bootstrap_draws=1000, seed=SEED + 1)
    result["cutoff_confirmation"] = {
        "seed": confirmation["seed"], "replications_per_row": confirmation["replications_per_row"],
        "bootstrap_draws_per_replication": confirmation["bootstrap_draws_per_replication"],
        "rows": [{key: row[key] for key in ("scenario", "sample_size", "paired_percentile_by_minimum_category_count",
                                            "paired_bca_at_minimum_category_count")}
                 for row in confirmation["rows"]],
    }
    followup = _undercoverage_followup(confirmation)
    result["small_sample_undercoverage"] = followup
    result["generation"] = generation_record(project, "python -m wtad kappa-validation", synthetic=True)
    path = project / "results/kappa_validation_synthetic.json"
    path.parent.mkdir(exist_ok=True)
    write_json(path, result)
    for row in result["rows"]:
        cutoff = row["paired_percentile_by_minimum_category_count"][str(MINIMUM_CATEGORY_COUNT)]
        bca = row["paired_bca_at_minimum_category_count"]
        print(f"{row['scenario']} n={row['sample_size']}: bias={row['bias_given_defined']:+.4f}, "
              f"percentile coverage={row['paired_percentile']['coverage']:.3f}, BCa coverage={row['paired_bca']['coverage']:.3f}, "
              f"projected exact coverage={row['projected_bonferroni_clopper_pearson']['coverage']:.3f}, "
              f"eligible percentile={cutoff['covered']}/{cutoff['replications']}, BCa={bca['covered']}/{bca['replications']}")
        for name, metrics in row.get("sparse_rule_wilson", {}).items():
            print(f"  {name}: covered={metrics['covered']}, defined={metrics['defined_intervals']}, "
                  f"fallback replications={metrics['replications']}")
    for row in followup["rows"]:
        methods = ("confirmation_percentile_m10", "confirmation_bca_m10", "followup_percentile_m10",
                   "followup_percentile_m15", "followup_bca_m10")
        print(f"{row['scenario']} n={row['sample_size']} follow-up: " + ", ".join(
            f"{name}={row[name]['covered']}/{row[name]['replications']}" for name in methods))
    print("results/kappa_validation_synthetic.json")
