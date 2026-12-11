"""Compare held-out distant partner shares within training partner-count bins."""

from dataclasses import asdict, dataclass
from hashlib import sha256

import numpy as np

from . import analysis_freeze, follow_null as null, follow_null_exploratory as replay, rq3
from .config import PROJECT_ROOT, load_paths
from .follow_exploratory import MIN_PARTNERS, _prepare_folds, _scored_dyads
from .follow_only import BRIDGE_LIMIT, ROLES
from .inference import interval_summary
from .pass1_state import write_json
from .results_manifest import generation_record
from .rq1 import share


MIN_BIN_ACCOUNTS = 30
BOOTSTRAP_SEED = 20261211
BOOTSTRAP_DRAWS = 999


def _layout(folds, defined):
    all_defined = defined.all()
    partners = tuple(fold.scored_partners if all_defined else fold.low_partners(defined) for fold in folds)
    eligible = np.flatnonzero((partners[0] >= MIN_PARTNERS) & (partners[1] >= MIN_PARTNERS))
    bins = []
    for counts in partners:
        powers = np.frexp(counts[eligible])[1] - 1
        bins.append([(max(MIN_PARTNERS, 2 ** int(power)), 2 ** (int(power) + 1) - 1, eligible[powers == power])
                     for power in np.unique(powers)])
    return partners, bins


def _groups(bins, training_share):
    groups = []
    for lower, upper, accounts in bins:
        third = len(accounts) // 3
        high = low = accounts[:0]
        if len(accounts) >= MIN_BIN_ACCOUNTS:
            ranked = accounts[rq3._descending(training_share[accounts])]
            high, low = ranked[:third], ranked[-third:]
        groups.append((lower, upper, accounts, high, low))
    return groups


def _group_means(group, training, evaluation, evaluation_share):
    return {"accounts": len(group), "mean_training_partners": float(training[group].mean()),
            "mean_evaluation_partners": float(evaluation[group].mean()),
            "mean_evaluation_distant_share": float(evaluation_share[group].mean())}


def _coverage(groups, fold, far, distant_counts):
    size = len(distant_counts)
    top = np.zeros(size, dtype=bool)
    budget = rq3._budget(size, 1)
    top[rq3._descending(distant_counts)[:budget]] = True
    usable = np.zeros(size, dtype=bool)
    for _, _, accounts, high, _ in groups:
        if len(high):
            usable[accounts] = True
    eligible = sum(len(accounts) for _, _, accounts, _, _ in groups)
    eligible_top = sum(int(top[accounts].sum()) for _, _, accounts, _, _ in groups)
    distant_ends = fold.partner_ends[:, far[fold.partner_dyads]]
    distant_covered = int(usable[distant_ends].any(axis=0).sum())
    return {
        "cohort_accounts": size, "eligible_accounts": eligible, "accounts_in_usable_bins": int(usable.sum()),
        "accounts_in_unusable_bins": eligible - int(usable.sum()),
        "evaluation_distant_dyads": distant_ends.shape[1], "evaluation_distant_dyads_covered": distant_covered,
        "evaluation_distant_dyads_covered_share": share(distant_covered, distant_ends.shape[1]),
        "top_1_percent_accounts": budget, "top_1_percent_accounts_in_usable_bins": int((top & usable).sum()),
        "top_1_percent_accounts_in_unusable_bins": eligible_top - int((top & usable).sum()),
        "top_1_percent_accounts_ineligible": budget - eligible_top,
    }, top


def _gap(high, low):
    return 100 * (high.mean(axis=-1) - low.mean(axis=-1))


def _weighted(values, weights):
    return np.average(values, axis=0, weights=weights) if weights else None


def _order(groups, evaluation_share, rng=None):
    gaps, weights, draws, bin_gaps = [], [], [], []
    for _, _, accounts, high, low in groups:
        if not len(high):
            bin_gaps.append(None)
            continue
        left, right = evaluation_share[high], evaluation_share[low]
        gap = float(_gap(left, right))
        bin_gaps.append(gap)
        gaps.append(gap)
        weights.append(len(accounts))
        if rng is not None:
            shape = (BOOTSTRAP_DRAWS, len(high))
            draws.append(_gap(left[rng.integers(len(left), size=shape)], right[rng.integers(len(right), size=shape)]))
    return _weighted(gaps, weights), _weighted(draws, weights) if rng is not None else None, bin_gaps


def _fold_report(training, evaluation, n, eval_n, eval_share, counts, far, groups, gaps, pooled, draws):
    coverage, top = _coverage(groups, evaluation, far, counts)
    bins = []
    for (lower, upper, accounts, high, low), gap in zip(groups, gaps, strict=True):
        bins.append({
            "training_partners_min": lower, "training_partners_max": upper,
            "accounts": len(accounts), "usable": bool(len(high)), "top_1_percent_accounts": int(top[accounts].sum()),
            "high": _group_means(high, n, eval_n, eval_share) if len(high) else None,
            "low": _group_means(low, n, eval_n, eval_share) if len(low) else None,
            "gap_pp": gap,
        })
    return {"training_fold": training.number, "evaluation_fold": evaluation.number, "pooled_gap_pp": pooled,
            "interval": _interval(draws), "coverage": coverage, "bins": bins}


def _interval(draws):
    return interval_summary([] if draws is None else draws, BOOTSTRAP_DRAWS)


def _average_orders(first, second):
    return (first + second) / 2 if first is not None and second is not None else None


def _measure(folds, far, layout, rngs=None):
    partners, bins = layout
    distant = [fold.low_partners(far) for fold in folds]
    shares = [np.divide(d, n, out=np.zeros(len(n)), where=n > 0) for d, n in zip(distant, partners, strict=True)]
    pooled_gaps, bootstraps, reports = [], [], []
    for train, evaluate in ((0, 1), (1, 0)):
        groups = _groups(bins[train], shares[train])
        pooled, draws, gaps = _order(groups, shares[evaluate], None if rngs is None else rngs[train])
        pooled_gaps.append(pooled)
        bootstraps.append(draws)
        if rngs is not None:
            reports.append(_fold_report(folds[train], folds[evaluate], partners[train], partners[evaluate],
                                        shares[evaluate], distant[train], far, groups, gaps, pooled, draws))
    headline = _average_orders(*pooled_gaps)
    if rngs is None:
        return headline
    return {"headline_gap_pp": headline, "interval": _interval(_average_orders(*bootstraps)), "fold_orders": reports}


@dataclass(frozen=True)
class _Reference:
    network: null._Network
    pairs: np.ndarray
    dyad_rows: np.ndarray
    minimum: int

    def classify(self, links, pairs, order):
        far = np.empty(len(pairs), dtype=bool)
        percentiles = null._score(self.network, links, pairs, order, self.minimum, far)
        defined = ~np.isnan(percentiles)
        return far[self.dyad_rows], defined[self.dyad_rows], len(pairs) - int(defined.sum())


def _sample_chain(reference, folds, layout, schedule, seed):
    draws = []
    for links, pairs, order, checks in replay._replay_draws(reference.network, reference.pairs, schedule, seed):
        gap = undefined = undefined_dyads = None
        if all(checks.values()):
            far, defined, undefined = reference.classify(links, pairs, order)
            undefined_dyads = len(defined) - int(defined.sum())
            gap = _measure(folds, far, _layout(folds, defined) if undefined_dyads else layout)
        draws.append({"gap": gap, "checks": checks, "undefined_reference_pairs": undefined,
                      "undefined_dyads": undefined_dyads})
    return draws


def _load_inputs(paths, topic, project):
    layers, cohort, scores, minimum, provenance, index = replay._load_cohort(paths, topic, project)
    network, rows = replay._cohort_network(index, cohort)
    scored, pairs = replay._reference_pairs(scores, rows)
    dyads = _scored_dyads(layers, scores)
    folds = _prepare_folds(layers, cohort, dyads)
    # Keep both directions in the reference when present, then count each partner once.
    reference_rows = {(min(a, b), max(a, b)): i for i, (a, b) in enumerate(scored)}
    dyad_rows = np.asarray([reference_rows[pair] for pair in dyads], dtype=np.intp)
    return _Reference(network, pairs, dyad_rows, minimum), folds, np.asarray(list(dyads.values()), dtype=bool), provenance


def _bootstrap_streams(topic, folds):
    return tuple(np.random.default_rng(np.random.SeedSequence([BOOTSTRAP_SEED, tuple(ROLES).index(topic), fold.number]))
                 for fold in folds)


def run_follow_bridge_matched(topic, *, project=PROJECT_ROOT):
    plan = (project / "analysis_plan.md").read_bytes()
    analysis_freeze.require_follow_amendment(plan.decode("utf-8-sig"))
    reference, folds, primary, provenance = _load_inputs(load_paths(project), topic, project)
    layout = _layout(folds, np.ones(len(primary), dtype=bool))
    observed = _measure(folds, primary, layout, _bootstrap_streams(topic, folds))
    pairs, order = null._ordered_pairs(reference.pairs, reference.network.offsets)
    far, defined, undefined = reference.classify(reference.network.links, pairs, order)
    cohort = _measure(folds, far, _layout(folds, defined), _bootstrap_streams(topic, folds))
    schedule = null._DEFAULT_SCHEDULE
    chains = replay._run_chains(_sample_chain, schedule, reference, folds, layout)
    summary = null._summarize(chains, cohort["headline_gap_pp"], schedule)
    generation = generation_record(
        project, f"python -m wtad follow-bridge-matched --topic {topic}", config_names=("pass2.toml",),
        plan_sha256=sha256(plan).hexdigest(), **provenance,
    )
    generation.pop("utc_time")
    generation.pop("git")
    output = project / "results" / f"follow_bridge_matched_{topic}.json"
    write_json(output, {
        "status": "exploratory", "topic": topic, "role": ROLES[topic], "synthetic": False,
        "link_unit": "unordered scored dyad", "gap_units": "percentage points", "interpretation": BRIDGE_LIMIT,
        "fold_seed": rq3.SEED, "min_partners_per_fold": MIN_PARTNERS, "min_bin_accounts": MIN_BIN_ACCOUNTS,
        "bootstrap": {"draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED,
                      "scope": "Resampling accounts within fixed groups does not cover dependence between partners."},
        "scored_dyads": len(primary), "observed_all_retained_reference": observed,
        "observed_cohort_reference": cohort,
        "null": {"configuration": asdict(schedule), "directed_reference_pairs": len(pairs),
                 "observed_undefined_reference_pairs": undefined,
                 "observed_undefined_dyads": len(defined) - int(defined.sum()),
                 "stationarity": null.STATIONARITY, **summary, "chains": chains},
        "generation": generation,
    })
    return output
