"""Pre-adjudication stance agreement, classifier validation and the blinded G2 gate."""

import math

import numpy as np

from .agreement import agreement_report, kappa_interval, kappa_values, measure, wilson
from .coding_roster import CODERS
from .config import load_project

LABELS = ("A", "B", "mixed", "neutral", "insufficient")
SIDES = LABELS[:2]
COLLAPSED_LABELS = (*SIDES, "not-assignable")
DEV_RELIABILITY_STAGE = "dev_reliability"


def _side_rate(reference, predicted, side, denominator_labels, weights):
    members = weights[denominator_labels == side]
    hits = (reference == side) & (predicted == side)
    total = members.sum()
    effective_n = float(total**2 / (members @ members)) if total else 0.
    rate = measure(weights[hits].sum(), total)
    return rate | {"wilson_95": wilson(rate["estimate"], effective_n),
                      "sample_numerator": int(hits.sum()), "sample_denominator": len(members),
                      "effective_denominator": effective_n}


def _bootstrap_kappa(matrix, cells, weights, strata, draws, seed):
    # Draw paired labels by multinomial resampling of the observed cells within each stratum.
    # Weights are constant inside each stratum. Census strata contribute their fixed counts.
    rng = np.random.default_rng(seed)
    matrices = np.zeros((draws, matrix.size))
    sampled_strata = []
    for probability, in_stratum in strata:
        counts = np.bincount(cells[in_stratum], minlength=matrix.size)
        weight = weights[in_stratum][0]
        if probability == 1:
            matrices += counts
        else:
            matrices += weight * rng.multinomial(int(counts.sum()), counts / counts.sum(), size=draws)
            sampled_strata.append((counts.reshape(matrix.shape), weight))
    jackknife_strata = None if strata[0][0] is None else sampled_strata
    return kappa_interval(matrix, kappa_values(matrices.reshape(-1, *matrix.shape)),
                          sampled_strata=jackknife_strata)


def evaluate_labels(reference, predicted, *, probabilities=None, strata=None, draws=2000, seed=20261206,
                    labels=LABELS, coder_roles=CODERS):
    """Use rows=reference and columns=prediction or second coder."""
    reference, predicted = np.asarray(reference), np.asarray(predicted)
    if (reference.ndim != 1 or reference.shape != predicted.shape or not len(reference)
            or not set(reference).union(predicted) <= set(labels) or draws < 1):
        raise ValueError("Evaluation requires two complete, aligned, nonempty sets of stance labels")
    size = len(reference)
    if probabilities is None:
        weights = np.ones(size)
        groups = [(None, np.ones(size, dtype=bool))]
    else:
        probabilities = np.asarray(probabilities, dtype=float)
        strata = np.asarray(strata)
        if (probabilities.shape != reference.shape or strata.shape != reference.shape
                or not np.all((probabilities > 0) & (probabilities <= 1))):
            raise ValueError("Evaluation requires a valid inclusion probability and stratum per row")
        weights = 1 / probabilities
        groups = []
        for key in np.unique(strata):
            in_stratum = strata == key
            rates = np.unique(probabilities[in_stratum])
            if len(rates) != 1:
                raise ValueError("Inclusion probabilities must be constant within each stratum")
            groups.append((rates[0], in_stratum))
    categories = len(labels)
    index = {label: i for i, label in enumerate(labels)}
    cells = np.array([categories * index[a] + index[b] for a, b in zip(reference, predicted, strict=True)])
    counts = np.bincount(cells, minlength=categories**2).reshape(categories, -1)
    matrix = np.bincount(cells, weights=weights, minlength=counts.size).reshape(counts.shape)
    squared = np.bincount(cells, weights=weights**2, minlength=counts.size).reshape(counts.shape)
    agreement = agreement_report(counts, labels, lambda: _bootstrap_kappa(matrix, cells, weights, groups, draws, seed),
                                 matrix=matrix, squared_weights=squared, coder_roles=coder_roles)
    by_side = {side: {"precision": _side_rate(reference, predicted, side, predicted, weights),
                     "recall": _side_rate(reference, predicted, side, reference, weights)} for side in SIDES}
    totals = matrix.sum(axis=1)
    majority = labels[int(np.argmax(totals))]
    binary_majority = SIDES[int(np.argmax(totals[:2]))] if totals[:2].sum() else None
    return {
        "labels": list(labels), "sample_size": size, "confusion_matrix": matrix.tolist(),
        **agreement,
        "by_side": by_side,
        "coverage": {"reference": measure(totals[:2].sum(), matrix.sum()),
                     "predicted": measure(matrix[:, :2].sum(), matrix.sum())},
        "majority_baseline": {"label": majority, **measure(totals.max(), matrix.sum()),
                              "binary_reference_only": {"label": binary_majority,
                                                        **measure(totals[:2].max(), totals[:2].sum())}},
    }


def validation_report(first, second, *, topic, stage, draws, seed, predictions=None, design=None,
                      coder_b_probabilities=None):
    """Compare independent coders, and score a held-out classifier against each one."""
    paired_first, paired_second = first, second
    paired_predictions, paired_design = predictions, design
    if coder_b_probabilities is not None:
        paired = np.array([label is not None for label in second])
        paired_first, paired_second = np.asarray(first)[paired], np.asarray(second)[paired]
        paired_predictions = np.asarray(predictions)[paired]
        paired_design = {"strata": np.asarray(design["strata"])[paired],
                         "probabilities": np.asarray(design["probabilities"])[paired] * coder_b_probabilities}
    report = {"topic": topic, "stage": stage, "pre_adjudication": True,
              "agreement": {"reference": CODERS[0], "second": CODERS[1],
                            "unweighted": evaluate_labels(paired_first, paired_second, draws=draws, seed=seed)}}
    if paired_design is not None:
        report["agreement"]["inverse_probability_weighted"] = evaluate_labels(
            paired_first, paired_second, **paired_design, draws=draws, seed=seed)
        if stage == "heldout":
            report["agreement"]["primary"] = "inverse_probability_weighted"
            report["agreement"]["descriptive"] = "unweighted"
    if stage in ("pilot", DEV_RELIABILITY_STAGE, "heldout"):
        a, b = ([label if label in SIDES else COLLAPSED_LABELS[-1] for label in coder]
                for coder in (paired_first, paired_second))
        collapsed = {"unweighted": evaluate_labels(a, b, labels=COLLAPSED_LABELS, draws=draws, seed=seed)}
        if paired_design is not None:
            collapsed["inverse_probability_weighted"] = evaluate_labels(
                a, b, **paired_design, labels=COLLAPSED_LABELS, draws=draws, seed=seed)
        report["agreement"]["collapsed"] = collapsed
    if predictions is not None:
        report["classifier"] = {}
        inputs = ((first, predictions, design), (paired_second, paired_predictions, paired_design))
        for coder, (labels, scored, weights) in zip(CODERS, inputs, strict=True):
            report["classifier"][coder] = {
                "unweighted": evaluate_labels(labels, scored, draws=draws, seed=seed,
                                              coder_roles=(coder, "classifier")),
                "inverse_probability_weighted": evaluate_labels(labels, scored, **weights, draws=draws, seed=seed,
                                                                coder_roles=(coder, "classifier")),
            }
    return report


def gate_input(report, oof_precision):
    if report["stage"] != DEV_RELIABILITY_STAGE:
        raise ValueError("G2 reliability requires the double-coded development subset")
    agreement = report["agreement"]["collapsed"]["unweighted"]
    verified = {side: int(agreement["confusion_matrix"][i][i]) for i, side in enumerate(SIDES)}
    return {"topic": report["topic"], "stage": report["stage"], "pre_adjudication": report["pre_adjudication"],
            "labels": agreement["labels"], "paired_users": agreement["sample_size"],
            "kappa": agreement["cohens_kappa"], "kappa_status": agreement["kappa_reporting"]["status"],
            "oof_precision": oof_precision, "verified_so_far": verified}


def development_reliability(reliability, thresholds):
    kappa = reliability["kappa"]["estimate"]
    threshold = thresholds["minimum_development_reliability_kappa"]
    users = reliability["paired_users"]
    minimum = thresholds["minimum_development_reliability_users"]
    passes = kappa is not None and (kappa >= threshold or math.isclose(kappa, threshold, rel_tol=0, abs_tol=1e-12))
    return {"value": kappa, "threshold": threshold, "pass": passes and users >= minimum,
            "paired_users": users, "minimum_paired_users": minimum, "kappa_status": reliability["kappa_status"],
            "bootstrap_95": reliability["kappa"]["bootstrap_95"],
            "bootstrap_method": reliability["kappa"]["bootstrap_method"]}


def _require_fields(data, fields):
    expected = set(fields.split())
    if not isinstance(data, dict) or set(data) != expected:
        extra = set(data) - expected if isinstance(data, dict) else set()
        raise ValueError(f"G2 requires only the blinded measurement fields {', '.join(sorted(expected))}"
                         + (f"; unexpected fields: {', '.join(sorted(extra))}" if extra else ""))


def _number(value, low, high=math.inf, *, integer=False):
    if type(value) not in (int, float) or (integer and type(value) is not int) or not math.isfinite(value):
        raise ValueError("Invalid G2 numeric field")
    if not low <= value <= high:
        raise ValueError("G2 numeric field is outside its valid range")
    return value


def _interval(value, low):
    if value is not None:
        if not isinstance(value, list) or len(value) != 2:
            raise ValueError("G2 intervals require two numeric bounds")
        _number(value[0], low, 1)
        _number(value[1], value[0], 1)


def gate_g2(reliability, feasibility, thresholds=None):
    """Evaluate §3.6 from strictly allowlisted measurement and blinded feasibility inputs."""
    _require_fields(reliability, "topic stage pre_adjudication labels paired_users kappa kappa_status "
                    "oof_precision verified_so_far")
    _require_fields(feasibility, "topic predicted_minority_side predicted_minority_accounts matched_target_posts "
                    "primary_interval_half_width_percentage_points")
    topic = feasibility["topic"]
    if (topic not in ("israel_palestine", "russia_ukraine") or reliability["topic"] != topic
            or reliability["pre_adjudication"] is not True or reliability["stage"] != DEV_RELIABILITY_STAGE
            or reliability["labels"] != list(COLLAPSED_LABELS)):
        raise ValueError("G2 requires topic-matched, collapsed pre-adjudication development agreement")
    kappa = reliability["kappa"]
    _require_fields(kappa, "estimate bootstrap_95 bootstrap_method bootstrap_draws defined_draws")
    if kappa["bootstrap_method"] != "bca":
        raise ValueError("G2 requires paired BCa for the development kappa interval")
    _interval(kappa["bootstrap_95"], -1)
    _number(kappa["bootstrap_draws"], int(kappa["estimate"] is not None), integer=True)
    _number(kappa["defined_draws"], 0, kappa["bootstrap_draws"], integer=True)
    status = reliability["kappa_status"]
    if status not in ("reported", "suppressed_sparse") or (status == "suppressed_sparse" and kappa["estimate"] is not None):
        raise ValueError("Invalid G2 kappa reporting status")
    thresholds = load_project()["thresholds"] if thresholds is None else thresholds
    _require_fields(thresholds, "status minimum_development_reliability_users minimum_development_reliability_kappa "
                    "minimum_development_minority_precision minimum_development_minority_precision_wilson_lower "
                    "minimum_predicted_minority_accounts minimum_matched_target_posts_for_central_comparison "
                    "maximum_primary_interval_half_width_percentage_points")
    if thresholds["status"] not in ("provisional", "frozen"):
        raise ValueError("G2 threshold status must be provisional or frozen")

    def criterion(value, setting, *, maximum=False):
        threshold = _number(thresholds[setting], 0)
        return {"value": value, "threshold": threshold,
                "pass": value is not None and (value <= threshold if maximum else value >= threshold)}

    estimate = kappa["estimate"]
    if estimate is not None:
        _number(estimate, -1, 1)
    paired = _number(reliability["paired_users"], 1, integer=True)
    minority = feasibility["predicted_minority_side"]
    if minority not in (*SIDES, "tie"):
        raise ValueError("The predicted minority side must be A, B or tie")
    minority_sides = SIDES if minority == "tie" else (minority,)
    precision_threshold = _number(thresholds["minimum_development_minority_precision"], 0, 1)
    lower_threshold = _number(thresholds["minimum_development_minority_precision_wilson_lower"], 0, 1)
    verified = reliability["verified_so_far"]
    _require_fields(verified, "A B")
    verified = {side: _number(value, 0, paired, integer=True) for side, value in verified.items()}
    _number(sum(verified.values()), 0, paired, integer=True)
    oof_counts = reliability["oof_precision"]
    if oof_counts is not None:
        _require_fields(oof_counts, "A B")
    precision = {}
    for side in SIDES:
        counts = {"numerator": 0, "denominator": 0} if oof_counts is None else oof_counts[side]
        _require_fields(counts, "numerator denominator")
        total = _number(counts["denominator"], 0, integer=True)
        hits = _number(counts["numerator"], 0, total, integer=True)
        if side in minority_sides:
            point = hits / total if total else None
            bounds = wilson(point, total)
            precision[side] = counts | {"estimate": point, "wilson_95": bounds, "pass": bounds is not None
                                        and point >= precision_threshold and bounds[0] >= lower_threshold}
    _number(thresholds["minimum_development_reliability_users"], 60, integer=True)
    _number(thresholds["minimum_development_reliability_kappa"], 0)
    width = feasibility["primary_interval_half_width_percentage_points"]
    results = {
        "development_reliability": development_reliability(reliability, thresholds),
        "development_minority_precision": {"threshold": precision_threshold, "wilson_lower_threshold": lower_threshold,
                                           "by_side": precision, "pass": all(row["pass"] for row in precision.values())},
        "predicted_minority_accounts": criterion(_number(feasibility["predicted_minority_accounts"], 0, integer=True),
                                                "minimum_predicted_minority_accounts"),
        "attainable_precision": criterion(_number(width, 0, 100) if width is not None else None,
                                          "maximum_primary_interval_half_width_percentage_points", maximum=True),
    }
    qualifies = all(result["pass"] for result in results.values())
    matched = criterion(_number(feasibility["matched_target_posts"], 0, integer=True),
                        "minimum_matched_target_posts_for_central_comparison")
    results["matched_target_posts"] = matched | {"scope": "central" if matched["pass"] else "eligible_subset"}
    return {"topic": topic, "qualifies": qualifies, "threshold_status": thresholds["status"],
            "verified_so_far": {side: verified[side] for side in minority_sides}, "criteria": results}
