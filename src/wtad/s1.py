"""Descriptive authored-event weekly series around the event and pre-event placebos."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from math import isfinite, sqrt

import numpy as np
from scipy.stats import t

from .config import PROJECT_ROOT, load_project
from .inference import fit_pooled, pooled_contrast
from .pass1_state import write_json
from .rq1 import LAYERS, difference, prepare_inputs, share

AUTHORED = ("reply", "quote")
WEEK = timedelta(days=7)
SEED = 20261214
PLANTED = {"reply": .20, "quote": .10}


def settings(project):
    config = load_project(project)
    event = config["archive"]["event_date"]
    s1 = config["s1"]
    weeks, comparison = s1["weeks_each_side"], s1["comparison_weeks_each_side"]
    placebos = s1["placebo_dates"]
    if (weeks < 1 or not 1 <= comparison <= weeks or len(set(placebos)) != len(placebos)
            or not placebos or event.weekday() != 5):
        raise ValueError("S1 requires positive window sizes, distinct placebos, and a Saturday event.")
    for date in placebos:
        if date.weekday() != event.weekday() or date + comparison * WEEK > event:
            raise ValueError("S1 placebo comparison bins must be Saturday-aligned and entirely pre-event.")
    return event, weeks, comparison, placebos


def _clock(date):
    return int(date.strftime("%Y%m%d")) * 10_000


def _fit(groups):
    rows = np.array([(actor, target, crossing, group)
                     for group, edges in enumerate(groups) for actor, target, crossing in edges],
                    dtype=np.int64).reshape(-1, 4)
    return fit_pooled(rows[:, :2], rows[:, 3], rows[:, 2], layer_count=len(groups))


def _stats(edges):
    count = len(edges)
    cross = sum(edge[2] for edge in edges)
    return {"events": count, "crossing": cross, "cross_share": share(cross, count),
            "active_senders": len({edge[0] for edge in edges}),
            "active_recipients": len({edge[1] for edge in edges})}


def _bin(edges):
    result = _stats(edges)
    fit = _fit((edges,))
    variance = fit.dyadic_covariance[0, 0]
    interval = None
    if fit.nodes > 1 and isfinite(variance) and variance >= 0:
        radius = t.ppf(.975, fit.nodes - 1) * sqrt(variance)
        center = result["cross_share"]
        interval = [max(0., center - radius), min(1., center + radius)]
    return result | {"dyadic_ci95": interval, "dyadic_nodes": int(fit.nodes)}


def _decompose(pre, post):
    first, second = _stats(pre), _stats(post)
    change = difference(second["cross_share"], first["cross_share"])
    interval = pooled_contrast(_fit((pre, post)), 1, 0, 5, measurement_adequate=False)["ci95_pp"]
    sender_stats = [(Counter(a for a, _, _ in edges), Counter(a for a, _, cross in edges if cross))
                    for edges in (pre, post)]
    persistent = sender_stats[0][0].keys() & sender_stats[1][0].keys()
    persistent_stats = [_stats([edge for edge in edges if edge[0] in persistent]) for edges in (pre, post)]
    gaps = [difference(full["cross_share"], common["cross_share"])
            for full, common in zip((first, second), persistent_stats, strict=True)]
    mix = behavior = None
    if persistent:
        mix, behavior = 0., 0.
        for actor in sorted(persistent):
            (w0, r0), (w1, r1) = (
                (total[actor] / stats["events"], crossing[actor] / total[actor])
                for (total, crossing), stats in zip(sender_stats, persistent_stats, strict=True)
            )
            mix += (w1 - w0) * (r1 + r0) / 2
            behavior += (r1 - r0) * (w1 + w0) / 2
    entry_exit = difference(gaps[1], gaps[0])
    activity = mix + entry_exit if mix is not None else None
    return {"pre": first, "post": second, "change_pp": None if change is None else 100 * change,
            "dyadic_ci95_pp": interval, "persistent_senders": len(persistent),
            "persistent_pre": persistent_stats[0], "persistent_post": persistent_stats[1],
            "full_minus_persistent_pp": [None if gap is None else 100 * gap for gap in gaps],
            "components_pp": {
                name: None if value is None else 100 * value
                for name, value in (
                    ("who_is_active", activity), ("persistent_sender_event_weights", mix),
                    ("entry_exit", entry_exit), ("how_active_users_behave", behavior),
                )
            }}


def estimate(interactions, stance, event, weeks, comparison, placebos, *, excluded=frozenset()):
    _, labels, _ = prepare_inputs((), stance)
    first_date = min(event - weeks * WEEK, *(date - comparison * WEEK for date in placebos))
    start, stop = _clock(first_date), _clock(event + weeks * WEEK)
    participants = {layer: set() for layer in LAYERS}
    weekly = defaultdict(list)
    for row in interactions:
        actor, target, layer = row["actor"], row["target_author"], row["layer"]
        if actor == target or actor not in labels or target not in labels:
            continue
        participants[layer].update((actor, target))
        if layer in AUTHORED and row["time_kind"] == "action" and row["time"] is not None:
            minute = row["time"]
            if start <= minute < stop:
                date = datetime.strptime(str(minute), "%Y%m%d%H%M").date()
                weekly[layer, (date - event).days // 7].append((actor, target, labels[actor] != labels[target]))
    panel = set.intersection(*participants.values())

    def analyze(exclusions):
        output = {"weekly": {}, "event_contrast": {}, "event_comparison": {},
                  "placebos": {date.isoformat(): {} for date in placebos}}
        for population in ("fixed_panel", "all_active_labelled"):
            for layer in AUTHORED:
                groups = {
                    week: [edge for edge in edges if edge[0] not in exclusions and edge[1] not in exclusions
                           and (population != "fixed_panel" or (edge[0] in panel and edge[1] in panel))]
                    for (key, week), edges in weekly.items() if key == layer
                }
                output["weekly"].setdefault(population, {})[layer] = [
                    {"week": week, "start": (event + week * WEEK).isoformat(),
                     "end_exclusive": (event + (week + 1) * WEEK).isoformat(), **_bin(groups.get(week, []))}
                    for week in range(-weeks, weeks)
                ]
                windows = [(output["event_contrast"], event, weeks),
                           (output["event_comparison"], event, comparison)]
                windows.extend((output["placebos"][date.isoformat()], date, comparison) for date in placebos)
                for results, date, width in windows:
                    boundary = (date - event).days // 7
                    pre = [edge for week in range(boundary - width, boundary) for edge in groups.get(week, [])]
                    post = [edge for week in range(boundary, boundary + width) for edge in groups.get(week, [])]
                    results.setdefault(population, {})[layer] = _decompose(pre, post)
        return output

    def bins(date, width):
        return {"boundary": date.isoformat(), "relative_weeks": list(range(-width, width)),
                "start_inclusive": (date - width * WEEK).isoformat(),
                "end_exclusive": (date + width * WEEK).isoformat()}

    return {
        "interpretation": "Descriptive comparisons around calendar dates. No causal claim.",
        "denominator": "Authored action-clock events with A/B labels on both endpoints, excluding self-actions.",
        "fixed_panel": "One intersection of eligible participants across all RQ1 layers, before binning.",
        "all_active_labelled": "All eligible events between labelled endpoints before the common-cohort restriction.",
        "inference": ("Marginal dyadic sandwich intervals with t reference on observed endpoint count minus one "
                      "degrees of freedom. Dyads may repeat inside or across the periods of a comparison. "
                      "Empty bins and negative variance estimates give undefined intervals."),
        "fixed_panel_accounts": len(panel),
        "windows": {"weekly_event": bins(event, weeks), "comparison_event": bins(event, comparison),
                    "placebos": [bins(date, comparison) for date in placebos]},
        **analyze(frozenset()),
        "coverage_exclusion": ({"affected_accounts_supplied": len(excluded), "results": analyze(excluded)}
                               if excluded else {"status": "No observed omission-account list supplied."}),
    }


def synthetic_inputs(event, weeks, comparison, placebos):
    rng = np.random.default_rng(SEED)
    common = range(48)
    early, late = range(48, 54), range(54, 60)
    stance = [{"user": user, "side": "A" if user % 2 == 0 else "B", "evidence_ids": [10_000 + user]}
              for user in (*common, *early, *late)]
    first_week = min(-weeks, *((date - event).days // 7 - comparison for date in placebos))

    def row(actor, target, layer, minute, kind):
        return {"actor": actor, "target_author": target, "layer": layer,
                "time": minute, "time_kind": kind, "target_post_id": 100 + target}

    interactions = [row(user, (user + 1) % 48, "repost", _clock(event), "source_post") for user in common]
    for week in range(first_week, weeks):
        minute = _clock(event + week * WEEK)
        for layer in AUTHORED:
            for actor in (*common, *(early if week < 0 else late)):
                baseline = 1 + 4 * (actor % 4 >= 2) + (layer == "reply")
                if actor in common:
                    # Balance the offsets across senders within each week while varying who crosses.
                    offset = 1 if (actor // 4 + week // 4) % 2 else -1
                    crossing = baseline + offset + (round(10 * PLANTED[layer]) if week >= 0 else 0)
                else:
                    crossing = 2 if actor in early else 6
                for crossed, count in ((True, crossing), (False, 10 - crossing)):
                    pool = [target for target in common if actor != target
                            and ((actor % 2 != target % 2) == crossed)]
                    for target in rng.choice(pool, size=count, replace=False):
                        interactions.append(row(actor, int(target), layer, minute, "action"))
    return interactions, stance


def run_s1(*, synthetic, topic=None, stance=None, coverage_exclusions=None, project=PROJECT_ROOT, command):
    from .analysis_inputs import ANALYSIS_CONFIGS, require_analysis_inputs
    from .pass1_state import file_sha256
    from .results_manifest import generation_record

    config = settings(project)
    if synthetic:
        interactions, labels = synthetic_inputs(*config)
        result = estimate(interactions, labels, *config) | {"synthetic": True, "seed": SEED}
        result["planted_level_shift_pp"] = {layer: 100 * shift for layer, shift in PLANTED.items()}
        for layer, planted in result["planted_level_shift_pp"].items():
            point = result["event_contrast"]["fixed_panel"][layer]["change_pp"]
            if abs(point - planted) > 1e-9 or any(abs(row["fixed_panel"][layer]["change_pp"]) > 1e-9
                                                   for row in result["placebos"].values()):
                raise RuntimeError(f"Synthetic S1 failed recovery or the placebo check for {layer}.")
        config_names, provenance = ("project.toml",), {}
    else:
        source = require_analysis_inputs(topic, stance, project=project, require_g2=True)
        excluded = set()
        if coverage_exclusions:
            excluded = {int(line) for line in coverage_exclusions.read_text(encoding="utf-8-sig").splitlines()
                        if line.strip()}
        result = estimate(source.interaction_rows(clock=True), source.stance_rows(), *config, excluded=excluded)
        result.update(synthetic=False, topic=source.topic)
        config_names, provenance = ANALYSIS_CONFIGS, source.provenance
        if coverage_exclusions:
            provenance["coverage_exclusions_sha256"] = file_sha256(coverage_exclusions)
    result["generation"] = generation_record(project, command, config_names=config_names,
                                             synthetic=synthetic, **provenance)
    name = "results/s1_synthetic.json" if synthetic else "results/s1.json"
    (project / "results").mkdir(exist_ok=True)
    write_json(project / name, result)
    for date, window in [("event", result["event_contrast"]), *result["placebos"].items()]:
        for layer, row in window["fixed_panel"].items():
            change, interval = row["change_pp"], row["dyadic_ci95_pp"]
            estimate_text = f"{change:.2f} pp" if change is not None else "undefined"
            interval_text = f"[{interval[0]:.2f}, {interval[1]:.2f}] pp" if interval else "undefined"
            print(f"{date} fixed-panel {layer}: {estimate_text}, 95% CI {interval_text}")
    print(name)
