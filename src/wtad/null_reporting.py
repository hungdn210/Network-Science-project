"""Convergence diagnostics and layer summaries for directed null draws."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import replace

import numpy as np
from scipy.special import ndtri
from scipy.stats import beta, rankdata

from .null_config import DiagnosticSettings, load_nulls
from .nulls import DirectedGraph, NullDraw, sample_event_null, sample_pair_null, stub_crossing_share
from .rq1 import LAYERS, cohort_variants, distinct_pairs, induce

MAX_DRAWS_PER_CHAIN = 4096


def _split(values):
    half = values.shape[1] // 2
    return np.concatenate((values[:, :half], values[:, -half:]), axis=0)


def _variance_estimates(values):
    n = values.shape[1]
    within = values.var(axis=1, ddof=1).mean()
    between = values.mean(axis=1).var(ddof=1)
    return within, (n - 1) / n * within + between


def _rank_normalize(values):
    ranks = rankdata(values, method="average").reshape(values.shape)
    return ndtri((ranks - 3 / 8) / (values.size + 1 / 4))


def _rhat(values):
    """Maximum of rank-normalized and folded rank-normalized split R-hat."""
    if values.shape[0] < 2 or values.shape[1] < 4 or np.ptp(values) == 0:
        return None
    split = _split(values)
    folded = np.abs(split - np.median(split))
    estimates = []
    for transformed in (split, folded):
        if np.ptp(transformed) == 0:
            continue
        within, variance = _variance_estimates(_rank_normalize(transformed))
        if within == 0:
            return None
        estimates.append(float(np.sqrt(variance / within)))
    return max(estimates, default=None)


def _autocovariances(values):
    n = values.shape[1]
    centered = values - values.mean(axis=1, keepdims=True)
    spectrum = np.fft.rfft(centered, n=2 * n, axis=1)
    return np.fft.irfft(np.abs(spectrum) ** 2, n=2 * n, axis=1)[:, :n] / n


def autocorrelations(values, max_lag: int) -> list[list[float] | None]:
    """Return per-chain sample autocorrelations, including lag zero."""
    covariances = _autocovariances(np.asarray(values, dtype=float))[:, :max_lag + 1]
    return [(chain / chain[0]).tolist() if chain[0] > 0 else None for chain in covariances]


def _ess(values):
    """Use split chains and Geyer's initial positive, monotone autocorrelation pairs."""
    values = np.asarray(values, dtype=float)
    if values.shape[1] < 4 or np.ptp(values) == 0:
        return 0.0
    split = _split(values)
    within, variance = _variance_estimates(split)
    if within == 0 or variance == 0:
        return 0.0
    autocorrelation = 1 - (within - _autocovariances(split).mean(axis=0)) / variance
    autocorrelation[0] = 1
    usable = len(autocorrelation) // 2 * 2
    pairs = autocorrelation[:usable].reshape(-1, 2).sum(axis=1)
    positive = np.minimum.accumulate(pairs)
    iact = max(1.0, -1 + 2 * positive[positive > 0].sum())
    return float(split.size / iact)


def _quantile_mcse(values, probability, ess):
    if ess == 0:
        return None
    # Map a beta probability interval of roughly one standard error to the empirical CDF.
    lower, upper = beta.ppf([0.1586552539, 0.8413447461],
                           1 + probability * ess, 1 + (1 - probability) * ess)
    limits = np.quantile(values, [lower, upper], method="inverted_cdf")
    return float((limits[1] - limits[0]) / 2)


def cross_share_chains(draws: Iterable[NullDraw]) -> np.ndarray:
    """Collect equal-length retained chains from the sampler's draw stream."""
    by_chain = defaultdict(list)
    for draw in draws:
        if not draw.warmup:
            by_chain[draw.chain].append(draw.cross_share)
    lengths = {len(chain) for chain in by_chain.values()}
    if len(lengths) > 1:
        raise ValueError("Null summaries require equal numbers of draws per chain")
    return np.array([by_chain[index] for index in sorted(by_chain)], dtype=float)


def diagnose_chains(chains: np.ndarray, settings: DiagnosticSettings) -> dict:
    """Summarize convergence and simulation error for a mean and central interval."""
    tail = (1 - settings.interval_mass) / 2
    lower, upper = np.quantile(chains, [tail, 1 - tail], method="inverted_cdf").tolist()
    mean_ess = _ess(chains)
    quantile_ess = [_ess(chains <= lower), _ess(chains >= upper)]
    ess = min(mean_ess, *quantile_ess)
    rhat = _rhat(chains)
    reasons = []
    if rhat is None or rhat > settings.max_rhat:
        reasons.append("R-hat is unavailable or above threshold")
    if ess < settings.min_ess:
        reasons.append("ESS is below threshold")
    return {
        "draws": chains.size,
        "rhat": rhat,
        "ess": ess,
        "mean_ess": mean_ess,
        "quantile_ess": quantile_ess,
        "iact_draws": chains.size / mean_ess if mean_ess else None,
        "mcse_mean": float(chains.std(ddof=1) / np.sqrt(mean_ess)) if mean_ess else None,
        "mcse_quantiles": [_quantile_mcse(chains, p, n_eff)
                           for p, n_eff in zip((tail, 1 - tail), quantile_ess)],
        "null_interval": [lower, upper] if not reasons else None,
        "interval_status": "uncalibrated" if reasons else "calibrated",
        "calibration_reasons": reasons,
    }


def summarize_layer(
    layer: str, observed_share: float | None, draws: Iterable[NullDraw],
    settings: DiagnosticSettings | None = None,
) -> dict:
    """Report a layer's null contrast and inclusive two-sided empirical tail.

    The tail counts draws at least as far from the pooled null mean as the
    observation. Its (k+1)/(n+1) estimate uses an indicator-ESS binomial MCSE
    with the regularized probability. A constant indicator uses the null mean's
    ESS as an approximation for the MCSE at an endpoint.
    """
    settings = settings or load_nulls().diagnostics
    chains = cross_share_chains(draws)
    summary = {"layer": layer, "observed_share": observed_share, "null_mean": None,
               "null_interval": None, "interval_status": "undefined", "difference_pp": None,
               "tail_probability": None, "tail_mcse": None}
    if observed_share is None or not chains.size or not np.isfinite(chains).all():
        return summary
    if not 0 <= observed_share <= 1:
        raise ValueError("Observed share must be in [0, 1]")
    diagnostics = diagnose_chains(chains, settings)
    mean = float(chains.mean())
    distance = abs(observed_share - mean)
    deviations = np.abs(chains - mean)
    extreme = (deviations >= distance) | np.isclose(deviations, distance, rtol=0, atol=1e-15)
    count = int(extreme.sum())
    tail = (count + 1) / (chains.size + 1)
    tail_ess = (_ess(extreme) if 0 < count < chains.size else diagnostics["mean_ess"])
    mcse = float(np.sqrt(tail * (1 - tail) / tail_ess)) if tail_ess else None
    return summary | diagnostics | {
        "null_mean": mean,
        "difference_pp": 100 * (observed_share - mean),
        "tail_probability": tail,
        "tail_exceedances": count,
        "tail_ess": tail_ess,
        "tail_mcse": mcse,
    }


def production_references(eligible, labels, project):
    settings = load_nulls(project)
    cohort = cohort_variants(eligible)["common"]
    layers = induce(eligible, cohort)
    sides = {node: labels[node] for node in sorted(cohort[LAYERS[0]])}
    result = {}
    for layer in LAYERS:
        result[layer] = {unit: production_reference(layer, layers[layer], sides, settings, unit)
                         for unit in ("pair", "event")}
    return result


def production_reference(layer, edges, sides, settings, unit):
    arcs = (sorted(distinct_pairs(edges)) if unit == "pair"
            else [(edge.actor, edge.target) for edge in edges])
    settings = replace(settings, seed=int(np.random.SeedSequence(
        settings.seed, spawn_key=(LAYERS.index(layer),)).generate_state(1)[0]))
    return _production_layer(layer, arcs, sides, settings, unit)


def _production_layer(layer, arcs, sides, settings, unit):
    if not arcs:
        return {"interval_status": "undefined", "analytic_stub_share": None, "trials": []}
    graph = DirectedGraph.from_labeled_arcs(arcs, sides)
    aa, ab, ba, _ = graph.cells
    analytic = stub_crossing_share((aa + ab) / len(arcs), (aa + ba) / len(arcs))
    trials = []
    draws_per_chain = getattr(settings, unit).samples_per_chain
    while True:
        trial = replace(settings, **{unit: replace(getattr(settings, unit), samples_per_chain=draws_per_chain)})
        draws = list(sample_pair_null(graph, trial, track_overlap=True) if unit == "pair"
                     else sample_event_null(graph, trial, method="switch"))
        report = summarize_layer(layer, graph.cross_share, draws, settings.diagnostics)
        traces = cross_share_chains(draws)
        last_draws = [draws[i] for i in range(draws_per_chain - 1, len(draws), draws_per_chain)]
        report |= {"draws_per_chain": draws_per_chain, "autocorrelations": autocorrelations(
            traces, settings.diagnostics.acf_lags), "cross_share_traces": traces.tolist(),
            "chain_moves": [{"proposed": row.move_proposed, "accepted": row.move_accepted,
                             "overlap": row.overlap} for row in last_draws]}
        if report["interval_status"] != "calibrated":
            for field in ("tail_probability", "tail_exceedances", "tail_ess", "tail_mcse"):
                report[field] = None
        trials.append(report)
        if report["interval_status"] == "calibrated" or draws_per_chain >= MAX_DRAWS_PER_CHAIN:
            return {"analytic_stub_share": analytic, "trial_seed": settings.seed, "trials": trials}
        draws_per_chain = min(MAX_DRAWS_PER_CHAIN, draws_per_chain * 2)
