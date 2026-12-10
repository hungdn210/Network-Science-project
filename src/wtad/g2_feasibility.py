"""Build G2's feasibility receipt using topology and permuted labels only."""

from collections import Counter
from math import inf, isfinite
import tomllib

import numpy as np
from scipy.stats import t

from .analysis_inputs import AnalysisInputs, require_retained_interfaces, retained_interface_paths
from .config import load_project
from .inference import contrast_se, fit_pooled
from .null_config import NullStream, null_rng
from .pass1_state import file_sha256, read_json, run_lock, write_json
from .rq1 import LAYERS, SIDES, Interaction, cohort_variants, distinct_pairs, induce
from .stance_model import METHOD

DRAWS = 999
PRIMARY = (LAYERS.index("reply"), LAYERS.index("repost"))


def feasible_topology(interactions, accounts):
    """Use eligibility membership only to induce a cohort and count matched posts."""
    eligible = {layer: [] for layer in LAYERS}
    for row in interactions:
        actor, author = row["actor"], row["target_author"]
        if actor != author and actor in accounts and author in accounts:
            layer = row["layer"]
            eligible[layer].append(Interaction(actor, author, layer, row["target_post_id"]))
    cohort = cohort_variants(eligible)["common"]
    edges = induce(eligible, cohort)
    matched = {edge.post for edge in edges["reply"]} & {edge.post for edge in edges["repost"]}
    return cohort[LAYERS[0]], edges, len(matched - {None})


def predicted_minority_sides(counts):
    """Return the smaller side of the common cohort, or both sides on a tie."""
    minority_count = min(counts[side] for side in SIDES)
    return tuple(side for side in SIDES if counts[side] == minority_count)


def projected_width(edges, cohort, minority, rng):
    accounts = {user: i for i, user in enumerate(sorted(cohort))}
    rows = [(accounts[a], accounts[b], code) for code, layer in enumerate(LAYERS)
            for a, b in sorted(distinct_pairs(edges[layer]))]
    data = np.asarray(rows, dtype=np.intp).reshape(-1, 3)
    endpoints, layers = data[:, :2], data[:, 2]
    left, right = PRIMARY
    nodes = np.unique(endpoints).size
    if nodes < 2 or not all((layers == code).any() for code in PRIMARY):
        return None, 0
    critical = 100 * t.ppf(0.975, nodes - 1)
    membership = np.arange(len(accounts)) < minority
    widths = []
    for _ in range(DRAWS):
        labels = rng.permutation(membership)
        outcomes = labels[endpoints[:, 0]] != labels[endpoints[:, 1]]
        se = contrast_se(fit_pooled(endpoints, layers, outcomes).dyadic_covariance, left, right)
        widths.append(critical * se if se is not None and se > 0 else inf)
    median = float(np.median(widths))
    return (median if isfinite(median) else None), sum(map(isfinite, widths))


def write_feasibility(source, model, topic, thresholds):
    with thresholds.open("rb") as stream:
        approved = tomllib.load(stream).get(topic, {})
    if approved.get("status") != "frozen":
        raise ValueError(f"Freeze the development thresholds for {topic} before computing G2 feasibility")
    predictions = model / f"stance_{topic}_{METHOD}.parquet"
    if not predictions.is_file():
        raise ValueError(f"Run stance-predict for {topic} before computing G2 feasibility")
    interactions, users, threshold, manifest, _ = require_retained_interfaces(source, topic)
    with run_lock(model):
        binding = prediction_binding(predictions, topic, thresholds, manifest)
        if read_json(model / "predictions.json") != binding:
            raise ValueError("Stance predictions do not match the approved thresholds and Pass 2 inputs")
        inputs = AnalysisInputs(topic, interactions, users, predictions, threshold, {})
        labels = {row["user"]: row["side"] for row in inputs.stance_rows(require_binary=False)
                  if row["side"] in SIDES}
        cohort, edges, matched = feasible_topology(inputs.interaction_rows(), labels.keys())
        counts = Counter(labels[user] for user in cohort)
        sides = predicted_minority_sides(counts)
        seed = load_project()["seeds"]["nulls"]
        rng = null_rng(seed, NullStream.G2_FEASIBILITY)
        width, defined = projected_width(edges, cohort, counts[sides[0]], rng)
        feasibility = {"topic": topic, "predicted_minority_side": "tie" if len(sides) == 2 else sides[0],
                       "predicted_minority_accounts": counts[sides[0]], "matched_target_posts": matched,
                       "primary_interval_half_width_percentage_points": width}
        target = model / "g2_feasibility.json"
        write_json(target, {"feasibility": feasibility, "projection": {
            "seed": seed, "stream": int(NullStream.G2_FEASIBILITY), "draws": DRAWS, "defined_draws": defined,
        }, "inputs": binding})
    print(target)


def prediction_binding(predictions, topic, thresholds, manifest_digest):
    return {"topic": topic, "thresholds_sha256": file_sha256(thresholds),
            "pass2_manifest_sha256": manifest_digest, "predictions_sha256": file_sha256(predictions)}


def read_feasibility(path, source, model, topic, thresholds):
    receipt = read_json(path)
    predictions = model / f"stance_{topic}_{METHOD}.parquet"
    manifest, _, _ = retained_interface_paths(source, topic)
    binding = prediction_binding(predictions, topic, thresholds, file_sha256(manifest))
    if receipt.get("inputs") != binding:
        raise ValueError("Regenerate the G2 feasibility receipt using the current stance predictions and thresholds")
    return receipt["feasibility"]
