"""Synthetic RQ3 validation and plots loaded from its saved JSON."""

import json
from collections import Counter
from time import perf_counter

import numpy as np

from .config import PROJECT_ROOT
from .figure_output import save_figure
from .rq1 import LAYERS, share
from .rq3 import (BRIDGE_NOTE, PERCENTAGES, SEED, _budget, _crossing, _partners, analyze, betweenness,
                  matching_cells, order_rngs, pair_fold, prepare_folds, projection, rank_statistics,
                  rank_training, removal_curve)

RESULT = "results/rq3_synthetic.json"
REMOVAL_FIGURE = "figures/rq3_removal_synthetic.png"
CONCENTRATION_FIGURE = "figures/rq3_concentration_synthetic.png"
NULL_DYAD_PROBABILITY = 0.065


def synthetic_inputs(size, rng, *, planted, reciprocal=False):
    """Sample independent dyads, increasing cross-side propensity around planted accounts."""
    stance = [{"user": node, "side": "AB"[node % 2]} for node in range(size)]
    bridges = set()
    if planted:
        for side in (0, 1):
            bridges.update(rng.choice(np.arange(side, size, 2), size=max(1, size // 40), replace=False).tolist())
    actors, targets = np.triu_indices(size, k=1)
    crosses = (actors % 2) != (targets % 2)
    touching_bridge = np.isin(actors, list(bridges)) | np.isin(targets, list(bridges))
    if planted:
        probabilities = np.where(crosses, np.where(touching_bridge, 0.13, 0.025),
                                 np.where(touching_bridge, 0.01, 0.11))
    else:
        probabilities = NULL_DYAD_PROBABILITY
    keep = rng.random(len(actors)) < probabilities
    actors, targets = actors[keep].tolist(), targets[keep].tolist()
    size = len(actors)
    rows = []

    def add(actor, target, layer):
        rows.append({"actor": actor, "target_author": target, "layer": LAYERS[layer], "target_post_id": len(rows)})

    for actor, target, layer, reverse, repeat, reciprocate, overlap in zip(
        actors, targets, rng.integers(len(LAYERS), size=size), *(rng.random(size) < p for p in (0.5, 0.08, 0.15, 0.22)),
        strict=True,
    ):
        if reverse:
            actor, target = target, actor
        add(actor, target, layer)
        if repeat and not reciprocal:
            add(actor, target, layer)
        if reciprocate or reciprocal:
            add(target, actor, layer)
        if overlap and not reciprocal:
            add(actor, target, (layer + 1) % len(LAYERS))
    return rows, stance, bridges


def _potential_crossings(training, seed):
    """Compute the hypothetical A/B split using only cohort IDs and sides."""
    side = np.array(training.sides)
    left, right = np.flatnonzero(side == "A"), np.flatnonzero(side == "B")
    actors, targets = [tuple(training.accounts[i] for i in indices) for indices in (left, right)]
    in_first = np.fromiter((pair_fold(a, b, seed) == 1 for a in actors for b in targets), dtype=bool,
                           count=len(left) * len(right)).reshape(len(left), len(right))
    return left, right, in_first


def _opportunity_diagnostics(potential, training_number, candidate_pools, bridge_order):
    """Expected retention gap under uniform independent dyads, conditional on the split."""
    left, right, in_first = potential
    evaluation = ~in_first if training_number == 1 else in_first
    size = len(bridge_order)
    opportunities = np.zeros(size, dtype=int)
    opportunities[left], opportunities[right] = evaluation.sum(axis=1), evaluation.sum(axis=0)
    gaps, exposure_gaps = [], []
    for pct in PERCENTAGES:
        target = bridge_order[:_budget(size, pct)]
        probabilities = np.zeros(size)
        for pool, count in candidate_pools[pct][0]:
            probabilities[pool] = count / len(pool)
        exposure_gaps.append(share(float(opportunities[target].sum() - opportunities @ probabilities), len(target)))
        retained = evaluation.copy()
        retained[np.isin(left, target), :] = False
        retained[:, np.isin(right, target)] = False
        # Matching samples independently across sides, so endpoint survival probabilities multiply.
        matched_expected = np.einsum("i,ij,j->", 1 - probabilities[left], evaluation, 1 - probabilities[right])
        gaps.append(share(float(retained.sum() - matched_expected), int(evaluation.sum())))
    return opportunities, gaps, exposure_gaps


def _coverage(counts):
    inside, below, above = (counts[key] for key in ("inside", "below", "above"))
    defined = inside + below + above
    return {"inside": inside, "below": below, "above": above, "defined": defined,
            "coverage": share(inside, defined),
            "claim_direction_false_positive_rate": {"numerator": below, "denominator": defined,
                                                    "rate": share(below, defined)}}


def _measurements(values):
    finite = np.asarray([value for value in values if value is not None], dtype=float)
    finite = finite[np.isfinite(finite)]
    return {"defined": len(finite), "mean": float(finite.mean()) if len(finite) else None}


def _correlation(a, b):
    if not len(a) or np.all(a == a[0]) or np.all(b == b[0]):
        return None
    return float(np.corrcoef(a, b)[0, 1])


def simulate_null(replications, *, size=360, random_draws=500, seed=SEED, distinct_splits=None, reciprocal=False):
    """Calibrate the unchanged comparator and diagnose the hash split under synthetic nulls."""
    if replications < 1 or (distinct_splits is not None and not 1 <= distinct_splits <= replications):
        raise ValueError("Use at least one replication and between one and that many splits")
    counters = {(order, pct): {"with_coarsening": Counter(), "without_coarsening": Counter()}
                for order in (1, 2) for pct in PERCENTAGES}
    shifted_counts = {key: Counter() for key in counters}
    gaps = {key: {"observed_retention_gap": [], "expected_gap_from_potential_dyads": [],
                  "target_minus_matched_evaluation_partners": []} for key in counters}
    correlations = {name: [] for name in ("potential_crossing_partners", "observed_undirected_degree",
                                         "observed_directed_total_degree", "observed_crossing_partners")}
    sequences = np.random.SeedSequence([seed, 1]).spawn(replications)
    split_rng = np.random.default_rng(np.random.SeedSequence([seed, 2]))
    fixed_seeds = split_rng.integers(2**32, size=distinct_splits).tolist() if distinct_splits else None
    for index, sequence in enumerate(sequences):
        split_index = index * distinct_splits // replications if distinct_splits else None
        split_seed = fixed_seeds[split_index] if fixed_seeds else int(sequence.generate_state(1)[0])
        rows, stance, _ = synthetic_inputs(size, np.random.default_rng(sequence), planted=False, reciprocal=reciprocal)
        folds, labels = prepare_folds(rows, stance, seed=split_seed)
        first, second = [rank_training(fold, labels) for fold in folds]
        assert first.accounts == second.accounts
        if index == 0 or split_seed != last_seed:
            potential = _potential_crossings(first, split_seed)
        last_seed = split_seed
        undirected_a, undirected_b = [_partners(fit.links, size) for fit in (first, second)]
        correlations["observed_undirected_degree"].append(_correlation(undirected_a, undirected_b))
        correlations["observed_directed_total_degree"].append(_correlation(first.total_degree, second.total_degree))
        correlations["observed_crossing_partners"].append(_correlation(first.cross_partners, second.cross_partners))
        opportunities = []
        for number, (train, test) in enumerate(((first, second), (second, first)), 1):
            pools = {pct: matching_cells(train, train.bridge_order[:_budget(size, pct)]) for pct in PERCENTAGES}
            potential_counts, expected_gaps, exposure_gaps = _opportunity_diagnostics(potential, number, pools,
                                                                                      train.bridge_order)
            opportunities.append(potential_counts)
            rng, _ = order_rngs(split_seed, number)
            # Independent removal draws when several null graphs share the same hashed split.
            if fixed_seeds:
                rng, _ = order_rngs(int(sequence.generate_state(1)[0]), number)
            crossing = _crossing(test.links, train.sides)
            if reciprocal:
                # Each dyad contributes two directions with identical retention.
                crossing = [(a, b, layer) for a, b, layer in crossing if a < b]
            curve = removal_curve(train, crossing, random_draws, rng, candidate_pools=pools)
            for row, expected_gap, exposure_gap in zip(curve, expected_gaps, exposure_gaps, strict=True):
                matched = row["matched_random"]
                if matched["interval95"] is None:
                    continue
                low, high = matched["interval95"]
                retained = row["targeted_retained_share"]
                key = (number, row["removed_percent"])
                group = "with_coarsening" if matched["coarsened_target_cells"] else "without_coarsening"
                status = "below" if retained < low else "above" if retained > high else "inside"
                counters[key][group][status] += 1
                if expected_gap is not None:
                    centered = retained - expected_gap
                    shifted_counts[key]["below" if centered < low else "above" if centered > high else "inside"] += 1
                gaps[key]["observed_retention_gap"].append(retained - matched["mean"])
                gaps[key]["expected_gap_from_potential_dyads"].append(expected_gap)
                gaps[key]["target_minus_matched_evaluation_partners"].append(exposure_gap)
        correlations["potential_crossing_partners"].append(_correlation(*opportunities))
    results = [{"training_fold": order, "removed_percent": pct, **_coverage(sum(groups.values(), Counter())),
                "coarsened": sum(groups["with_coarsening"].values()),
                "by_coarsening": {name: _coverage(counts) for name, counts in groups.items()},
                "opportunity_centered_sensitivity": _coverage(shifted_counts[order, pct]),
                "opportunity_diagnostics": {name: _measurements(values) for name, values in gaps[order, pct].items()}}
               for (order, pct), groups in counters.items()]
    pooled = _coverage(Counter({status: sum(row[status] for row in results) for status in ("inside", "below", "above")}))
    return {"replications": replications, "accounts_per_replication": size, "draws_per_comparison": random_draws,
            "seed": seed, "dyad_probability": NULL_DYAD_PROBABILITY, "distinct_hash_splits": distinct_splits or replications,
            "shared_hash_split_seeds": fixed_seeds, "reciprocal_pairs_only": reciprocal,
            "nominal_coverage": 0.95, "comparisons": results,
            "claim_direction": "targeted removal retains strictly fewer held-out links than the 2.5% matched quantile",
            "claim_direction_false_positive_rate": pooled["claim_direction_false_positive_rate"],
            "pooled_coverage": pooled["coverage"],
            "mean_fold_pearson_correlations": {name: _measurements(values) for name, values in correlations.items()}}


def approximation_check(seed=SEED):
    rows, stance, _ = synthetic_inputs(240, np.random.default_rng(seed), planted=True)
    folds, labels = prepare_folds(rows, stance, seed=seed)
    graph = projection(rank_training(folds[0], labels))
    exact, _ = betweenness(graph, seed)
    approximate, k = betweenness(graph, seed, exact_limit=0)
    error = approximate - exact
    rho, precision = rank_statistics(approximate[:, None], exact, 12)
    return {
        "nodes": len(graph), "edges": graph.number_of_edges(), "seed": seed, "sampled_sources": k,
        "mean_absolute_error": float(np.abs(error).mean()),
        "root_mean_squared_error": float(np.sqrt(np.mean(error ** 2))),
        "maximum_absolute_error": float(np.abs(error).max()),
        "spearman": float(rho[0]), "top_12_precision": float(precision[0]),
    }


def run_synthetic(project=PROJECT_ROOT):
    started = perf_counter()
    rows, stance, bridges = synthetic_inputs(640, np.random.default_rng(SEED), planted=True)
    planted = analyze(rows, stance, seed=SEED)
    folds, labels = prepare_folds(rows, stance, seed=SEED)
    for fold, order in zip(folds, planted["fold_orders"], strict=True):
        row = next(row for row in order["removal_curve"] if row["removed_percent"] == 5)
        lead = row["matched_random"]["interval95"][0] - row["targeted_retained_share"]
        if lead < 0.10:
            raise RuntimeError("Planted 5% removal failed to beat the lower matched envelope by 10 percentage points")
        training = rank_training(fold, labels)
        is_planted = np.isin(training.accounts, sorted(bridges))
        order["synthetic_plant_recovery"] = {
            "planted_accounts_in_targeted_top_5_percent": int(is_planted[training.bridge_order[:row["removed_count"]]].sum()),
            "median_training_partners_planted": float(np.median(training.cross_partners[is_planted])),
            "median_training_partners_other": float(np.median(training.cross_partners[~is_planted])),
        }
    null = simulate_null(200)
    large_null = simulate_null(100, size=2_000, seed=SEED + 1, distinct_splits=4)
    reciprocal_null = simulate_null(100, size=2_000, seed=SEED + 1, distinct_splits=4, reciprocal=True)
    if null["pooled_coverage"] is None or abs(null["pooled_coverage"] - null["nominal_coverage"]) > 0.04:
        raise RuntimeError(f"Null coverage was {null['pooled_coverage']}; expected about 95%")
    report = {"synthetic": True, "interpretation": BRIDGE_NOTE, "seed": SEED,
              "planted_bridge_count": len(bridges), "planted": planted, "null": null, "large_null": large_null,
              "reciprocal_null": reciprocal_null, "betweenness_approximation": approximation_check()}
    destination = project / RESULT
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, allow_nan=False, sort_keys=True) + "\n",
                           encoding="utf-8", newline="\n")
    draw_figures(project)
    print(f"RQ3 synthetic: {len(bridges)} planted accounts, {perf_counter() - started:.2f} seconds")
    for simulation in (null, large_null, reciprocal_null):
        fpr = simulation["claim_direction_false_positive_rate"]
        model = "Reciprocal null" if simulation["reciprocal_pairs_only"] else "Null"
        print(f"{model} at {simulation['accounts_per_replication']:,} accounts: {simulation['replications']} replications, "
              f"{simulation['pooled_coverage']:.2%} pooled coverage, "
              f"claim-direction false positives {fpr['numerator']}/{fpr['denominator']} ({fpr['rate']:.2%})")
    print(destination)
    return report


def draw_figures(project=PROJECT_ROOT, *, real=False):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    report = json.loads((project / ("results/rq3.json" if real else RESULT)).read_text(encoding="utf-8"))
    low_overlap = real and "low_overlap_crossing" in report
    if low_overlap:
        report = report["low_overlap_crossing"]
    elif not real:
        report = report["planted"]
    contact = "low-overlap crossing" if low_overlap else "crossing"
    (project / "figures").mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4), sharey=True, layout="constrained")
    for ax, order in zip(axes, report["fold_orders"], strict=True):
        rows = order["removal_curve"]
        x = [row["removed_percent"] for row in rows]
        random = [row["matched_random"] for row in rows]
        low, high = zip(*(row["interval95"] or (np.nan, np.nan) for row in random), strict=True)
        ax.fill_between(x, low, high, color="#267e8b", alpha=0.18, label="Matched random 95% envelope")
        ax.plot(x, [row["mean"] for row in random], color="#267e8b", label="Matched random mean")
        ax.plot(x, [row["high_degree_retained_share"] for row in rows], "s--", color="#60567e", label="High degree")
        ax.plot(x, [row["targeted_retained_share"] for row in rows], "o-", color="#b5492d",
                label="Low-overlap cross-stance partners" if low_overlap else "Cross-side partners")
        ax.set(title=f"Train {order['training_fold']} · evaluate {order['evaluation_fold']}",
               xlabel="Eligible accounts removed", xticks=x, ylim=(0, 1))
        ax.xaxis.set_major_formatter(PercentFormatter(100))
        ax.yaxis.set_major_formatter(PercentFormatter(1))
    axes[0].set_ylabel(f"Held-out {contact} links retained")
    axes[1].legend(loc="lower left", fontsize=8)
    save_figure(fig, project / ("figures/rq3_removal.png" if real else REMOVAL_FIGURE), dpi=170)
    plt.close(fig)

    concentration = report["concentration"]
    x = concentration["top_percent"]
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4), sharey=True, layout="constrained")
    for ax, role, color in zip(axes, ("senders", "recipients"), ("#b5492d", "#267e8b"), strict=True):
        for scope, label, style in (("pooled", "All selected layers", "-"),
                                    ("pairs_in_multiple_layers", "Pairs in multiple layers", "--")):
            row = concentration["scopes"][scope][role]
            gini = row["gini"]
            ax.plot(x, row["top_share"], style, color=color,
                    label=f"{label} (Gini {gini:.2f})" if gini is not None else label)
        ax.plot(x, concentration["top_accounts_in_every_layer"][role]["pooled_pair_share"], ":", color="#60567e",
                label="Top accounts shared by every layer")
        ax.set(title=role.capitalize(), xlabel=f"Top share of {contact} {role}", ylim=(0, 1), xlim=(0, 100))
        ax.xaxis.set_major_formatter(PercentFormatter(100))
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        ax.legend(loc="lower right", fontsize=8)
    axes[0].set_ylabel(f"Share of {contact} pairs")
    save_figure(fig, project / ("figures/rq3_concentration.png" if real else CONCENTRATION_FIGURE), dpi=170)
    plt.close(fig)
