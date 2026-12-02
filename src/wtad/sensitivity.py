"""One-at-a-time sensitivity comparisons for the registered RQ1 analysis."""

from collections import Counter

import numpy as np

from .inference import (cluster_share_draws, fit_pooled, interval_summary, label_error_sensitivity,
                        layer_observations, pooled_contrasts)
from .rq1 import (CONTRASTS, LAYERS, SIDES, cohort_report, cohort_variants, contrast_name, difference,
                  distinct_pairs, induce, post_reactions, prepare_inputs, share)
from .rq1_synthetic import SEED, estimate_same_post
from .stance_model import Thresholds

SCHEMA_VERSION = 1
CONTRAST_NAMES = tuple(contrast_name(a, b) for a, b in CONTRASTS)


def _variant(estimates=None, *, reason=None, sign_changes=()):
    return {"status": "unavailable" if estimates is None else "estimated", "reason": reason,
            "estimates": estimates, "sign_changes": list(sign_changes)}


def _estimates(scope, unit, layers, contrasts, **details):
    contrasts = {name: row | {"status": "undefined" if row["effect_pp"] is None else "estimated",
                             "reason": "A compared layer has a zero denominator." if row["effect_pp"] is None else None}
                 for name, row in contrasts.items()}
    return {"scope": scope, "unit": unit, "layers": layers, "contrasts": contrasts, "details": details}


def _layer_count(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator, "estimate": share(numerator, denominator)}


def _sign_change(name, why, before, after, reference_scope, variant_scope, reference_denominators, variant_denominators):
    return {"contrast": name, "reason": why, "before_pp": before, "after_pp": after,
            "reference_scope": reference_scope, "variant_scope": variant_scope,
            "reference_denominators": reference_denominators, "variant_denominators": variant_denominators}


def _sign_changes(reference, alternative, why):
    result = []
    for (left, right), name in zip(CONTRASTS, CONTRAST_NAMES, strict=True):
        before = reference["contrasts"][name]["effect_pp"]
        after = alternative["contrasts"][name]["effect_pp"]
        if before is not None and after is not None and before * after < 0:
            denominators = [{layer: frame["layers"][layer]["denominator"] for layer in (left, right)}
                            for frame in (reference, alternative)]
            result.append(_sign_change(name, why, before, after, reference["scope"], alternative["scope"], *denominators))
    return result


def _dyadic(arcs, labels, sesoi, direction=None, sender_only=False):
    endpoints, codes, crossing = layer_observations(arcs, labels)
    if direction:
        from_sender_side = np.array([labels[a] == direction[0] for a in endpoints[:, 0]], dtype=bool)
        crossing = crossing & from_sender_side
        if sender_only:
            endpoints, codes, crossing = endpoints[from_sender_side], codes[from_sender_side], crossing[from_sender_side]
    return pooled_contrasts(fit_pooled(endpoints, codes, crossing), sesoi, measurement_adequate=False)


def _arcs(edges, unit):
    if unit == "pairs":
        return {layer: sorted(distinct_pairs(edges[layer])) for layer in LAYERS}
    return {layer: [(edge.actor, edge.target) for edge in edges[layer]] for layer in LAYERS}


def _estimate_population(eligible, labels, cohort, choices, population, sesoi, unit="pairs", **details):
    edges = induce(eligible, cohort)
    counts = cohort_report(eligible, edges, cohort, choices, labels, include_account_ids=False)
    layers = {layer: _layer_count(counts[layer][unit]["crossing"], counts[layer][unit]["total"])
              for layer in LAYERS}
    return _estimates(population, unit, layers, _dyadic(_arcs(edges, unit), labels, sesoi),
                      account_and_edge_attrition=counts, **details)


def _matched_counts(edges):
    _, reactions = post_reactions(edges)
    return {"pairwise": {contrast_name(a, b): sum(a in layers and b in layers for layers in reactions.values())
                         for a, b in CONTRASTS},
            "all_three": sum(len(layers) == len(LAYERS) for layers in reactions.values())}


def _frame(rows, stance, population, sesoi, *, matched=False):
    eligible, labels, attrition = prepare_inputs(rows, stance)
    cohorts = cohort_variants(eligible)
    common = cohorts["common"]
    details = {"label_attrition": attrition}
    if matched:
        details["matched_posts"] = _matched_counts(induce(eligible, common))
    return _estimate_population(eligible, labels, common, cohorts, population, sesoi, **details)


def _compare(reference, alternative, why):
    return _variant(alternative, sign_changes=_sign_changes(reference, alternative, why))


def _directional(edges, labels, population, unit, direction, denominator, mixing, sesoi):
    sender_only = denominator == "sender_side"
    layers = {}
    for layer in LAYERS:
        counts = mixing[layer][unit]
        cell = counts["directional_shares"][direction]
        layers[layer] = _layer_count(cell["numerator"], cell["sender_side_denominator"] if sender_only else counts["total"])
    return _estimates(population, f"{unit}_{denominator}", layers,
                      _dyadic(_arcs(edges, unit), labels, sesoi, direction, sender_only))


def _actor_balanced(edges, labels, draws, rng):
    observations = []
    layers = {}
    for code, layer in enumerate(LAYERS):
        numerators, denominators = Counter(), Counter()
        for actor, target in sorted(distinct_pairs(edges[layer])):
            denominators[actor] += 1
            numerators[actor] += labels[actor] != labels[target]
        rates = [(actor, code, numerators[actor] / count) for actor, count in denominators.items()]
        observations.extend(rates)
        layers[layer] = _layer_count(sum(value for _, _, value in rates), len(rates))
    actors, codes, rates = zip(*observations, strict=True) if observations else ([], [], [])
    samples = cluster_share_draws(actors, np.array(codes, dtype=np.intp), rates, draws, rng)
    contrasts = {}
    for left, right in CONTRASTS:
        gap = difference(layers[left]["estimate"], layers[right]["estimate"])
        contrasts[contrast_name(left, right)] = {
            "effect_pp": None if gap is None else 100 * gap,
            "actor_bootstrap_pp": interval_summary(samples[:, LAYERS.index(left)] - samples[:, LAYERS.index(right)],
                                                    draws, scale=100),
        }
    return _estimates("common", "active_actors", layers, contrasts)


def _post_variant(ladders):
    changes = []

    def denominator(step, estimate):
        counts = estimate["weighted_totals"] if step == "equal_weight_within_post" else estimate["layers"]
        return {layer: value["total"] for layer, value in counts.items()}

    for population, scopes in ladders.items():
        for scope, contrasts in scopes.items():
            population_scope = f"{population}/{scope}"
            for name, row in contrasts.items():
                prior = None
                for step, estimate in row["estimates"].items():
                    gap = estimate["difference"]
                    estimate["status"] = "undefined" if gap is None else "estimated"
                    estimate["reason"] = "A compared layer has a zero denominator." if gap is None else None
                    current = (step, gap, denominator(step, estimate))
                    if gap is not None and gap != 0:
                        if prior and prior[1] * gap < 0:
                            changes.append(_sign_change(
                                name, f"The denominator changed from {prior[0]} to {step}.",
                                100 * prior[1], 100 * gap, f"{population_scope}/{prior[0]}",
                                f"{population_scope}/{step}", prior[2], current[2]))
                        prior = current
                    if scope == "all_three":
                        pairwise = scopes["pairwise"][name]["estimates"][step]
                        reference = pairwise["difference"]
                        if reference is not None and gap is not None and reference * gap < 0:
                            changes.append(_sign_change(
                                name, f"Restricted {step} to posts with all three layers.",
                                100 * reference, 100 * gap, f"{population}/pairwise/{step}",
                                f"{population_scope}/{step}", denominator(step, pairwise), current[2]))
                if current[1] is not None:
                    for record in row["leave_one_target_author_out"]:
                        effect = record["effect_without_author_pp"]
                        if effect is not None and current[1] * effect < 0:
                            changes.append(_sign_change(
                                name, "Removed one matched target author's posts.",
                                100 * current[1], effect, f"{population_scope}/{current[0]}",
                                f"{population_scope}/leave_one_target_author_out", current[2],
                                dict.fromkeys(current[2], record["posts_remaining"])))
    return _variant(ladders, sign_changes=changes)


def _relabel(stance, evidence, probabilities, cutoffs, k):
    scores = np.array([probabilities.get(row["user"], np.nan) for row in stance])
    return [row | {"side": ("insufficient" if evidence.get(row["user"], 0) < k else side)}
            for row, side in zip(stance, cutoffs.classify(scores), strict=True)]


def _held_out_variants(inputs, stance, baseline, event, posts, edges, labels, sesoi, draws, rng):
    unavailable = _variant(reason="The archived independent held-out returns are missing.")
    if inputs.held_out is None:
        return {"production": unavailable, "human": unavailable}, unavailable
    if any(labels.get(user, "insufficient") != assigned for user, (assigned, _, _) in inputs.held_out.items()
           if assigned in SIDES or user in labels):
        raise ValueError("Held-out predictions do not match the production labels")
    human = {user: harry for user, (_, harry, teammate) in inputs.held_out.items()
             if harry == teammate and harry in SIDES and user in labels}
    if human:
        paired = [row for row in stance if row["user"] in human]
        coded = [row | {"side": human[row["user"]]} for row in paired]
        lost = len(labels) - len(human)
        production = _frame(inputs.rows, paired, "concordant_binary_humans_production_labels", sesoi)
        alternative = _frame(inputs.rows, coded, "concordant_binary_humans_human_labels", sesoi)
        for frame in (production, alternative):
            frame["details"].update(matched_label_accounts=len(human), binary_accounts_outside_scope=lost)
        human_result = {
            "production": _compare(baseline, production, "Restricted to accounts with concordant independent binary human labels."),
            "human": _compare(production, alternative, "Reassigned labels from concordant human coding on the same accounts and edges."),
        }
    else:
        unavailable = _variant(reason="No concordant binary human labels overlap production binary eligibility.")
        human_result = {"production": unavailable, "human": unavailable}
    counts = {side: (sum(a == side and h in SIDES and h != a for a, h, _ in inputs.held_out.values()),
                     sum(a == side and h == a for a, h, _ in inputs.held_out.values())) for side in SIDES}
    if not all(sum(row) for row in counts.values()):
        return human_result, _variant(reason="Each assigned side needs a held-out case with a binary Harry reference.")
    errors = label_error_sensitivity(edges, labels, counts, draws, rng)
    errors["fixed_pair_denominators"] = {layer: baseline["layers"][layer]["denominator"] for layer in LAYERS}
    errors["fixed_event_denominators"] = {layer: len(edges[layer]) for layer in LAYERS}
    errors["fixed_matched_posts"] = _matched_counts(edges)
    errors["observed_pair_estimates"] = baseline
    changes = []
    for reference in (baseline, event):
        unit = reference["unit"]
        revised = reference | {"scope": "common_with_simulated_label_error", "contrasts": {
            name: {"effect_pp": estimate["median"]} for name, estimate in errors["contrasts_pp"][unit].items()}}
        unit_changes = _sign_changes(
            reference, revised, f"Propagated held-out classification error across the same accounts and {unit}.")
        changes.extend(unit_changes)
    for scope, estimates in errors["same_post_contrasts_pp"].items():
        for (left, right), name in zip(CONTRASTS, CONTRAST_NAMES, strict=True):
            row = posts["common"][scope][name]
            gap = row["estimates"]["equal_weight_within_post"]["difference"]
            median = estimates[name]["median"]
            if gap is not None and median is not None and gap * median < 0:
                denominators = dict.fromkeys((left, right), row["matched_posts"])
                changes.append(_sign_change(
                    name, "Propagated classification error across the same matched posts.", 100 * gap, median,
                    f"common/{scope}/equal_weight_within_post", f"common/{scope}/simulated_label_error",
                    denominators, denominators))
    return human_result, _variant(errors, sign_changes=changes)


def _coverage(inputs, eligible, labels, cohorts, baseline, sesoi):
    if inputs.excluded is None:
        removal = _variant(reason="The private list of accounts with CSV-only occurrences is missing.")
    else:
        common = cohorts["common"]
        kept = {layer: common[layer] - inputs.excluded for layer in LAYERS}
        removal = _compare(baseline, _estimate_population(
            eligible, labels, kept, cohorts, "fixed_common_minus_omitted_accounts", sesoi),
            "Removed both endpoint roles of known omission accounts in the original common cohort.")
    if inputs.missing_action_ceilings is None:
        return {"exclude_accounts": removal, "bounds": _variant(reason="Layer ceilings from release reconciliation are missing.")}
    mix = baseline["details"]["account_and_edge_attrition"]
    bounds = {}
    for unit in ("pairs", "events"):
        bounds[unit] = {}
        for layer in LAYERS:
            counts = mix[layer][unit]
            maximum = inputs.missing_action_ceilings[layer]
            crossing, total = counts["crossing"], counts["total"]
            bounds[unit][layer] = {"numerator": crossing, "observed_denominator": total,
                                   "maximum_additional_units": maximum,
                                   "bounds": [share(crossing, total + maximum),
                                              share(crossing + maximum, total + maximum)] if total or maximum else None}
    return {"exclude_accounts": removal, "bounds": _variant({
        "scope": "fixed common cohort, projected additions only",
        "assumption": "Each additional eligible event needs a CSV-only candidate action. Each added pair needs at least one event.",
        "layers": bounds})}


def estimate_sensitivities(inputs, stance, eligible, labels, rq1, sesoi, *, draws=999):
    """Produce the fixed set of registered comparisons, including unavailable variants."""
    rng = np.random.default_rng(np.random.SeedSequence(SEED, spawn_key=(19,)))
    cohorts = cohort_variants(eligible)
    common = cohorts["common"]
    edges = induce(eligible, common)
    baseline = _estimate_population(eligible, labels, common, cohorts, "common", sesoi)
    event = _estimate_population(eligible, labels, common, cohorts, "common", sesoi, "events")
    refs = rq1.get("null_references")
    units = {"pairs": _variant(baseline), "events": _compare(
        baseline, event, "Repeated reactions on the same directed pair contribute separately to the event denominator.")}
    units["matching_nulls"] = (_variant(refs) if refs is not None else
                               _variant(reason="Matching nulls were omitted from this internal run."))
    cohorts_result = {"common": _variant(baseline)}
    for population in ("union", "layer_specific"):
        alternate = _estimate_population(eligible, labels, cohorts[population], cohorts, population, sesoi)
        cohorts_result[population] = _compare(baseline, alternate, f"Induced layers on the {population} account population.")
    directions = {}
    for unit, reference in (("pairs", baseline), ("events", event)):
        directions[unit] = {}
        for direction in ("AB", "BA"):
            population = f"common_{direction}"
            mixing = reference["details"]["account_and_edge_attrition"]
            all_units = _directional(edges, labels, population, unit, direction, "all", mixing, sesoi)
            senders = _directional(edges, labels, population, unit, direction, "sender_side", mixing, sesoi)
            directions[unit][direction] = {
                "all": _compare(reference, all_units, f"Only {direction} crossings contribute to the numerator."),
                "sender_side": _compare(all_units, senders, f"The denominator includes units sent by side {direction[0]}."),
            }
        for denominator in ("all", "sender_side"):
            ab = directions[unit]["AB"][denominator]["estimates"]
            ba = directions[unit]["BA"][denominator]
            ba["sign_changes"].extend(_sign_changes(
                ab, ba["estimates"], f"Compared A-to-B with B-to-A using the {denominator} denominator rule."))
    post = {"pooled": _post_variant(rq1["same_post"])}
    for direction in ("AB", "BA"):
        post[direction] = _post_variant({
            population: estimate_same_post(induce(eligible, cohorts[population]), labels, draws, rng, direction=direction)
            for population in ("common", "union")})
    rows = inputs.rows
    dual = _variant(reason="The retained interaction interface is missing action flags.")
    if all("flags" in row for row in rows):
        alternate = _frame((row for row in rows if "dual_action" not in (row["flags"] or ())), stance,
                           "no_authored_dual_action_legs", sesoi)
        dual = _compare(baseline, alternate, "Removed both authored legs of dual actions and rebuilt the common cohort.")
    language = _variant(reason="Source language requires the linked Pass 1 posts or source-English flags.")
    english = inputs.english_sources
    if english is not None or all("source_english" in row for row in rows):
        alternate = _frame((row for row in rows if row["layer"] == "repost" or (
            row["source_post_id"] in english if english is not None else row["source_english"] is True)),
                           stance, "english_authored_source_and_target", sesoi)
        language = _compare(baseline, alternate, "Required English sources for reply and quote and rebuilt the common cohort.")
    broad = _variant(reason="Broad sensitivity requires the linked archive and the frozen production classifier.")
    if inputs.broad is not None:
        alternate = _frame(*inputs.broad, "broad_english_targets", sesoi)
        broad = _compare(baseline, alternate, "Rebuilt broad topical eligibility, reserved evidence, labels and the common cohort.")
    late = _variant(reason="The retained interaction interface is missing the late-target marker.")
    if all("late_target" in row for row in rows):
        alternate = _frame((row for row in rows if not row["late_target"]), stance,
                           "targets_through_2024_03_04", sesoi, matched=True)
        alternate["details"]["baseline_matched_posts"] = _matched_counts(edges)
        late = _compare(baseline, alternate, "Excluded targets dated 5–18 March and rebuilt the common cohort.")
    degree = Counter(node for arcs in _arcs(edges, "pairs").values() for pair in arcs for node in pair)
    busiest = set(sorted(common[LAYERS[0]], key=lambda node: (-degree[node], node))[:10])
    busy = _estimate_population(edges, labels, {layer: common[layer] - busiest for layer in LAYERS},
                                cohorts, "fixed_common_minus_ten_busiest", sesoi, removed_accounts=len(busiest))
    actor = _actor_balanced(edges, labels, draws, rng)
    k5 = [row | {"side": "insufficient"} if inputs.evidence.get(row["user"], 0) < 5 else row for row in stance]
    evidence_threshold = {"k3": _variant(baseline), "k5": _compare(
        baseline, _frame(rows, k5, "eligible_k5", sesoi), "Required at least five reserved posts and rebuilt the cohort.")}
    missing_scores = _variant(reason="The frozen production model and calibrated probabilities are required.")
    evidence_threshold["k1"] = missing_scores
    label_threshold = {"frozen": _variant(baseline), "looser": missing_scores, "tighter": missing_scores}
    if inputs.cutoffs is not None and inputs.probabilities is not None:
        frozen = inputs.cutoffs
        label_threshold["frozen"] = _variant(baseline | {"details": baseline["details"] | {
            "cutoffs": {"b_max": frozen.b_max, "a_min": frozen.a_min}}})
        primary_users = {row["user"] for row in stance}
        # Include accounts which had no primary prediction because they were below k = 3.
        score_rows = list(stance) + [{"user": user, "side": "insufficient"} for user in sorted(inputs.probabilities)
                                     if user not in primary_users]
        rescored = _relabel(score_rows, inputs.evidence, inputs.probabilities, frozen, 3)
        if labels != {row["user"]: row["side"] for row in rescored if row["side"] in SIDES}:
            raise ValueError("Frozen model rescore disagrees with primary binary assignments")
        k1 = _relabel(score_rows, inputs.evidence, inputs.probabilities, frozen, 1)
        evidence_threshold["k1"] = _compare(
            baseline, _frame(rows, k1, "eligible_k1", sesoi), "Required at least one reserved post and rebuilt the cohort.")
        for name, step in (("looser", 0.05), ("tighter", -0.05)):
            cutoff = Thresholds(float(np.clip(frozen.b_max + step, 0, .49)),
                                float(np.clip(frozen.a_min - step, .51, 1)))
            alternate = _frame(rows, _relabel(score_rows, inputs.evidence, inputs.probabilities, cutoff, 3),
                               f"{name}_label_cutoffs", sesoi)
            alternate["details"]["cutoffs"] = {"b_max": cutoff.b_max, "a_min": cutoff.a_min}
            label_threshold[name] = _compare(baseline, alternate, "Changed A/B probability eligibility and rebuilt the cohort.")
    label_source, error = _held_out_variants(inputs, stance, baseline, event, rq1["same_post"],
                                             edges, labels, sesoi, draws, rng)
    return {
        "unit": units,
        "cohort": cohorts_result,
        "direction": directions,
        "same_post": post,
        "dual_action": {"with": _variant(baseline), "without": dual},
        "dictionary": {"strict": _variant(baseline), "broad": broad},
        "language": {"target_english": _variant(baseline), "source_and_target_english": language},
        "evidence_threshold": evidence_threshold,
        "label_threshold": label_threshold,
        "label_source": label_source,
        "busiest_accounts": {"all": _variant(baseline), "without_ten_busiest": _compare(
            baseline, busy, "Removed the ten highest total pair-degree accounts from the fixed common cohort.")},
        "actor_weighting": {"pair_weighted": _variant(baseline), "actor_balanced": _compare(
            baseline, actor, "Changed the weighting from outgoing pairs to active actors.")},
        "label_error": error,
        "dependence": _variant({"scope": "common", "unit": "pairs", "layers": baseline["layers"],
                                "dyadic": rq1["pooled_pair_lpm"]["contrasts"],
                                **rq1["pooled_pair_lpm"]["cluster_bootstraps"]}),
        "late_targets": {"full_window": _variant(baseline), "without_final_14_days": late},
        "release_coverage": _coverage(inputs, eligible, labels, cohorts, baseline, sesoi),
    }
