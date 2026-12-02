"""Monte Carlo coverage on directed networks with fixed binary node sides."""

import numpy as np
from scipy.stats import t

from .inference import cluster_share_draws, contrast_se, fit_pooled


def simulate_coverage(*, nodes=2_000, pairs_per_layer=20_000, replications=1_000,
                      bootstrap_draws=199, seed=20261210):
    """Sample candidate arcs and retain them with endpoint-dependent probabilities.

    For a layer with marginal crossing share mu and retention rate r, set
    the baseline probabilities of retaining cross- and same-side arcs to
    r*mu/q and r*(1-mu)/(1-q), where q is the known candidate cross share.
    Add a mean-zero signed contribution of both endpoints to these
    probabilities. The marginal share is E[cross ties]/E[all ties] = mu.
    Each replication draws fresh node effects and candidate arcs.
    """
    if nodes < 4 or pairs_per_layer < 1 or replications < 1 or bootstrap_draws < 2:
        raise ValueError("Coverage simulation requires at least four nodes and positive sample sizes")
    retention = 0.45
    candidates = round(pairs_per_layer / retention)
    possible = nodes * (nodes - 1)
    if candidates > possible:
        raise ValueError("Too many candidate arcs for the node count")
    shares = np.array([0.36, 0.52])
    truth = float(shares[1] - shares[0])
    q = 2 * (nodes // 2) * (nodes - nodes // 2) / possible
    crossing_retention = retention * shares / q
    same_retention = retention * (1 - shares) / (1 - q)
    actor_amplitude, target_amplitude = 0.14, 0.11
    baselines = np.r_[crossing_retention, same_retention]
    headroom = np.minimum(baselines, 1 - baselines).min()
    if headroom < actor_amplitude + target_amplitude:
        scale = float(headroom / (actor_amplitude + target_amplitude))
        actor_amplitude *= scale
        target_amplitude *= scale
    network_rng, bootstrap_rng = map(np.random.default_rng, np.random.SeedSequence(seed).spawn(2))
    methods = ("iid", "dyadic", "actor_bootstrap", "target_bootstrap")
    covered = dict.fromkeys(methods, 0)
    defined = dict.fromkeys(methods, 0)
    widths = dict.fromkeys(methods, 0.0)
    errors = []
    observed_pairs = np.zeros(2, dtype=np.int64)
    observed_nodes = 0
    dyadic_criticals = t.ppf(0.975, np.arange(nodes))
    for _ in range(replications):
        effect = network_rng.choice((-1, 1), size=nodes)
        endpoint_parts, layer_parts, outcome_parts = [], [], []
        for i in range(2):
            ids = network_rng.choice(possible, candidates, replace=False, shuffle=False)
            actor, target = np.divmod(ids, nodes - 1)
            target += target >= actor
            cross = (actor < nodes // 2) != (target < nodes // 2)
            baseline = np.where(cross, crossing_retention[i], same_retention[i])
            node_term = actor_amplitude * effect[actor] + target_amplitude * effect[target]
            probability = baseline + (2 * i - 1) * np.where(cross, node_term, -node_term)
            selected = network_rng.random(candidates) < probability
            endpoint_parts.append(np.column_stack((actor[selected], target[selected])))
            layer_parts.append(np.full(selected.sum(), i, dtype=np.intp))
            outcome_parts.append(cross[selected])
        endpoints = np.concatenate(endpoint_parts)
        layer = np.concatenate(layer_parts)
        outcome = np.concatenate(outcome_parts)
        fit = fit_pooled(endpoints, layer, outcome, layer_count=2)
        observed_pairs += fit.counts
        observed_nodes += fit.nodes
        estimate = fit.contrast(1, 0)
        if estimate is None:
            continue
        errors.append(estimate - truth)
        intervals = {}
        for method, covariance, critical in (
            ("iid", fit.iid_covariance, t.ppf(0.975, len(outcome) - 2)),
            ("dyadic", fit.dyadic_covariance, dyadic_criticals[fit.nodes - 1]),
        ):
            se = contrast_se(covariance, 1, 0)
            if se is not None and se > 0:
                intervals[method] = (estimate - critical * se, estimate + critical * se)
        for role, ids in zip(("actor", "target"), endpoints.T, strict=True):
            draws = cluster_share_draws(ids, layer, outcome, bootstrap_draws, bootstrap_rng, layer_count=2)
            gaps = draws[:, 1] - draws[:, 0]
            valid = gaps[np.isfinite(gaps)]
            if len(valid):
                intervals[f"{role}_bootstrap"] = np.quantile(valid, [0.025, 0.975])
        for method, (low, high) in intervals.items():
            defined[method] += 1
            covered[method] += bool(low <= truth <= high)
            widths[method] += high - low

    def summarize(method):
        n = defined[method]
        coverage = covered[method] / n if n else None
        return {
            "coverage": coverage,
            "covered": covered[method],
            "defined_intervals": n,
            "undefined_intervals": replications - n,
            "coverage_mcse": float(np.sqrt(coverage * (1 - coverage) / n)) if n else None,
            "mean_interval_width_pp": 100 * widths[method] / n if n else None,
        }

    return {
        "synthetic": True,
        "seed": seed,
        "replications": replications,
        "bootstrap_draws_per_replication": bootstrap_draws,
        "nodes": nodes,
        "mean_active_nodes": observed_nodes / replications,
        "candidate_directed_pairs_per_layer": candidates,
        "expected_pairs_per_layer": candidates * retention,
        "mean_observed_pairs": dict(zip(("repost", "reply"), (observed_pairs / replications).tolist())),
        "node_effect": {"distribution": "equal-probability -1 or 1", "actor_amplitude": actor_amplitude,
                        "target_amplitude": target_amplitude, "opposite_signs_by_layer": True},
        "true_cross_shares": dict(zip(("repost", "reply"), shares.tolist())),
        "true_reply_minus_repost_pp": 100 * truth,
        "empirical_bias_pp": float(100 * np.mean(errors)) if errors else None,
        "empirical_sd_pp": float(100 * np.std(errors, ddof=1)) if len(errors) >= 2 else None,
        "methods": {method: summarize(method) for method in methods},
    }
