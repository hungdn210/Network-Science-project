"""Synthetic fixture, reporting, plots and the real-run prerequisite check."""

import json
import os
import re
from pathlib import Path
from time import perf_counter

import numpy as np

from .analysis_freeze import has_frozen_marker
from .config import PROJECT_ROOT, load_project
from .figure_output import save_figure
from .inference import (cluster_bootstraps, fit_pooled, label_error_sensitivity,
                        pair_observations, pooled_contrasts, same_post_inference)
from .rq1 import (CONTRASTS, LAYERS, cohort_report, cohort_variants,
                  contrast_name, induce, prepare_inputs, same_post_ladders)
from .rq1_coverage import simulate_coverage

RESULT = "results/rq1_synthetic.json"
COVERAGE_RESULT = "results/inference_coverage_synthetic.json"
SEED = 20261211


def require_real_inputs(stance, project=PROJECT_ROOT, *, analysis="RQ1"):
    """Check the plan before looking for a supplied stance interface."""
    plan = project / "analysis_plan.md"
    if not plan.is_file() or not has_frozen_marker(plan.read_text(encoding="utf-8-sig")):
        raise RuntimeError(f"Real {analysis} requires an affirmative FROZEN marker in analysis_plan.md and stance labels.")
    path = Path(stance) if stance is not None else None
    if path is None or not re.fullmatch(r"stance_.+_.+\.parquet", path.name) or not (project / path).is_file():
        raise RuntimeError(f"Real {analysis} requires --stance with an existing stance_<topic>_<method>.parquet "
                           "and a FROZEN marker in analysis_plan.md.")
    raise RuntimeError(f"The plan and stance prerequisites are present. Real {analysis} execution is a stub.")


def synthetic_inputs(rng):
    """Generate the physical interactions export and plan §7.3 stance row mappings."""
    sides = {node: "A" if node % 2 == 0 else "B" for node in range(72)}
    sides.update({72: "A", 73: "B", 74: "A", 75: "mixed", 76: "neutral", 77: "insufficient"})
    stance = [
        {"user": node, "side": side, "confidence": 0.9 if side in ("A", "B") else 0.4,
         "evidence_post_ids": [8_000 + node]}
        for node, side in sides.items()
    ]
    interactions = []

    def add(actor, target, layer, post):
        interactions.append({
            "actor": int(actor),
            "target_author": target,
            "layer": layer,
            "target_post_id": post,
            "time": 202402151200 if layer == "repost" else 202402161200,
            "time_kind": "source_post" if layer == "repost" else "action",
            "flags": [],
            "source_post_id": 20_000 + len(interactions),
            "late_target": False,
        })

    for index in range(190):
        post, target = 1_000 + index, index % 40
        for i, layer in enumerate(LAYERS):
            if (index + 4 * i) % 13 < 3:
                continue
            cross_probability = (0.30, 0.48, 0.42)[i] + (0.13 if index % 2 else -0.13)
            same = [node for node in range(72) if sides[node] == sides[target] and node != target]
            cross = [node for node in range(72) if sides[node] != sides[target]]
            count = int(rng.integers(4, 13))
            cross_count = rng.binomial(count, cross_probability)
            actors = np.r_[rng.choice(same, count - cross_count, replace=False),
                           rng.choice(cross, cross_count, replace=False)]
            for actor in actors:
                add(actor, target, layer, post)
                if layer != "repost" and rng.random() < (0.2 if sides[actor] == sides[target] else 0.1):
                    add(actor, target, layer, post)
    for i, layer in enumerate(LAYERS):
        add(72 + i, 0, layer, 2_000 + i)
        add(75, 0, layer, 2_010 + i)
        add(1, 76, layer, 2_020 + i)
        add(77, 78, layer, 2_030 + i)
    return interactions, stance


def estimate_synthetic(sesoi_pp, *, seed=SEED, bootstrap_draws=999, label_draws=999):
    data_seed, bootstrap_seed, label_seed = np.random.SeedSequence(seed).spawn(3)
    data_rng, label_rng = map(np.random.default_rng, (data_seed, label_seed))
    interactions, stance = synthetic_inputs(data_rng)
    eligible, labels, attrition = prepare_inputs(interactions, stance)
    estimates = estimate_rq1(eligible, labels, attrition, sesoi_pp, np.random.default_rng(bootstrap_seed),
                            bootstrap_draws=bootstrap_draws, measurement_adequate=True,
                            include_account_ids=True)
    induced = induce(eligible, cohort_variants(eligible)["common"])
    return {
        "synthetic": True,
        "seed": seed,
        "interface_rows": {"interactions_synthetic": len(interactions),
                           "stance_synthetic_simulated": len(stance)},
        **estimates,
        "label_error_common_cohort": label_error_sensitivity(
            induced, labels, {"A": (8, 192), "B": (16, 184)}, label_draws, label_rng
        ),
    }


def estimate_rq1(eligible, labels, attrition, sesoi_pp, bootstrap_rng, *, bootstrap_draws=999,
                 measurement_adequate=False, include_account_ids=False):
    cohorts = cohort_variants(eligible)
    induced = {name: induce(eligible, cohort) for name, cohort in cohorts.items()}
    mixing = {name: cohort_report(eligible, induced[name], cohort, cohorts, labels,
                                  include_account_ids=include_account_ids)
              for name, cohort in cohorts.items()}
    raw = {layer: mixing["common"][layer]["pairs"]["cross_share"] for layer in LAYERS}
    same_post = {population: estimate_same_post(induced[population], labels, bootstrap_draws, bootstrap_rng,
                                               include_account_ids=include_account_ids)
                 for population in ("common", "union")}
    return {
        "layers": list(LAYERS),
        "sesoi_pp": sesoi_pp,
        "label_attrition": attrition,
        "mixing_by_cohort": mixing,
        "same_post": same_post,
        "pooled_pair_lpm": estimate_pair_inference(induced["common"], labels, raw, sesoi_pp,
                                                   bootstrap_draws, bootstrap_rng,
                                                   measurement_adequate=measurement_adequate),
    }


def estimate_same_post(edges, labels, draws, rng, *, include_account_ids=False, direction=None):
    ladders, differences = same_post_ladders(edges, labels, direction=direction)
    for scope, contrasts in ladders.items():
        for key, row in contrasts.items():
            inference = same_post_inference(differences[scope][key], draws, rng)
            if not include_account_ids:
                # Sort by effect so the public ordering does not depend on private IDs.
                records = inference["leave_one_target_author_out"]
                for record in records:
                    del record["target_author"]
                records.sort(key=lambda record: (record["posts_remaining"], record["effect_without_author_pp"] or 0))
            row.update(inference)
    return ladders


def estimate_pair_inference(edges, labels, raw, sesoi_pp, draws, rng, *, measurement_adequate=False):
    endpoints, layer_codes, crossing = pair_observations(edges, labels)
    fit = fit_pooled(endpoints, layer_codes, crossing)
    for a, b in CONTRASTS:
        expected = raw[a] - raw[b] if raw[a] is not None and raw[b] is not None else None
        if fit.contrast(LAYERS.index(a), LAYERS.index(b)) != expected:
            raise RuntimeError(f"Pooled coefficient does not equal raw share difference for {a} and {b}")
    return {
        "cohort": "common",
        "nodes": int(fit.nodes),
        "coefficients_cross_shares": raw,
        "contrasts_match_raw_exactly": True,
        "dyadic_variance_multiplier": fit.nodes / (fit.nodes - 1) if fit.nodes > 1 else None,
        "wald_df": int(fit.nodes - 1) if fit.nodes > 1 else None,
        "contrasts": pooled_contrasts(fit, sesoi_pp, measurement_adequate=measurement_adequate),
        "cluster_bootstraps": cluster_bootstraps(endpoints, layer_codes, crossing, draws, rng),
    }


def draw_figures(project=PROJECT_ROOT, *, real=False):
    """Read the saved RQ1 JSON as the source of both figures."""
    cache = project / ".uv-cache" / "matplotlib"
    cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(cache))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    result = json.loads((project / ("results/rq1.json" if real else RESULT)).read_text(encoding="utf-8"))
    destination = project / "figures"
    destination.mkdir(parents=True, exist_ok=True)

    def save(fig, name):
        save_figure(fig, destination / f"{name}.png", dpi=160)
        save_figure(fig, destination / f"{name}.pdf")
        plt.close(fig)

    fig, (pooled, ladder) = plt.subplots(1, 2, figsize=(11, 4.9), layout="constrained")
    fig.suptitle("Cross-side mixing in the common cohort" if real
                 else "Cross-side mixing in the synthetic common cohort")
    bound = result["sesoi_pp"]
    pooled.axvspan(-bound, bound, color="#e9edf2")
    pooled.axvline(0, color="#708090", lw=0.8)
    keys = [contrast_name(a, b) for a, b in CONTRASTS]
    labels = [f"{a.capitalize()} − {b}" for a, b in CONTRASTS]
    for i, key in enumerate(keys):
        row = result["pooled_pair_lpm"]["contrasts"][key]
        if row["ci95_pp"] is not None:
            pooled.hlines(i, *row["ci95_pp"], color="#176a73", lw=2)
        if row["effect_pp"] is not None:
            pooled.plot(row["effect_pp"], i, "o", color="#176a73")
    pooled.set(yticks=range(len(keys)), yticklabels=labels, xlabel="Difference (percentage points)",
               title="Directed pairs with dyadic 95% intervals")
    pooled.invert_yaxis()
    step_labels = ["Actor–author\npairs", "Actor once\nper post", "Shared\nposts", "Equal weight\nper post"]
    steps = ("actor_author_pairs", "actor_once_per_post", "actor_once_per_shared_post",
             "equal_weight_within_post")
    for key, label in zip(keys, labels, strict=True):
        estimates = result["same_post"]["common"]["pairwise"][key]["estimates"]
        gaps = [estimates[step]["difference"] for step in steps]
        ladder.plot(range(4), [100 * gap if gap is not None else np.nan for gap in gaps],
                    "o-", label=label)
    ladder.axhline(0, color="#708090", lw=0.8)
    ladder.set(xticks=range(4), xticklabels=step_labels, ylabel="Difference (percentage points)",
               title="Same-post ladder")
    ladder.legend(frameon=False)
    save(fig, "rq1" if real else "rq1_synthetic")

    if real:
        return
    coverage = result["coverage"]
    fig, ax = plt.subplots(figsize=(7.5, 4), layout="constrained")
    names = {"iid": "Naive iid", "dyadic": "Dyadic",
             "actor_bootstrap": "Actor bootstrap", "target_bootstrap": "Target bootstrap"}
    ax.axvline(0.95, color="#708090", ls="--", label="Nominal 95%")
    for i, (method, label) in enumerate(names.items()):
        row = coverage["methods"][method]
        if row["coverage"] is not None:
            ax.errorbar(row["coverage"], i, xerr=1.96 * row["coverage_mcse"],
                        fmt="o", capsize=3, color="#176a73")
    ax.set(yticks=range(len(names)), yticklabels=list(names.values()), xlim=(0, 1.01),
           xlabel="Empirical coverage (bars show 95% Monte Carlo intervals)",
           title=f"Synthetic reply − repost coverage, {coverage['replications']:,} networks")
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.legend(frameon=False, loc="lower left")
    save(fig, "inference_coverage_synthetic")


def run_synthetic(project=PROJECT_ROOT):
    start = perf_counter()
    result = estimate_synthetic(load_project(project)["inference"]["sesoi_percentage_points"])
    print(f"RQ1 estimators and sensitivities: {perf_counter() - start:.2f}s", flush=True)
    coverage_start = perf_counter()
    coverage = simulate_coverage()
    print(f"Coverage ({coverage['replications']:,} replications): {perf_counter() - coverage_start:.2f}s")
    result["coverage"] = coverage
    (project / "results").mkdir(parents=True, exist_ok=True)
    for path, data in ((COVERAGE_RESULT, coverage), (RESULT, result)):
        (project / path).write_text(json.dumps(data, allow_nan=False, indent=2, sort_keys=True) + "\n",
                                    encoding="utf-8", newline="\n")
        print(path)
    draw_figures(project)
    print("figures/rq1_synthetic and figures/inference_coverage_synthetic (PNG and PDF)")
