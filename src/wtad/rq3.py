"""Held-out analysis of cross-side links.

Bridge is a structural description only.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import blake2b

import networkx as nx
import numpy as np
from scipy.stats import rankdata

from .inference import interval_summary
from .config import PROJECT_ROOT
from .rq1 import Interaction, LAYERS, cohort_variants, prepare_inputs, share

BRIDGE_NOTE = "Bridge is a structural description only."
PERCENTAGES = (1, 2, 5, 10)
BETWEENNESS_SOURCES = 128
EXACT_BETWEENNESS_LIMIT = 500
SEED = 20261212
MATCHING_RULE = (
    "Match side and separate training in/out-degree bins 0, 1, 2–3, 4–7, and so on. "
    "Within each side, merge adjacent bin indices in groups of 2, 4, 8, and so on along both axes "
    "until every targeted cell has at least two candidates per selected account or the side is pooled. "
    "Sample each cell's target quota uniformly without replacement, including targeted accounts in the pool."
)
LINK_UNIT = "distinct directed actor–target pair per selected layer"
PROJECTION = "simple undirected unweighted union of training pairs across selected layers, including isolates"


@dataclass(frozen=True)
class Fold:
    number: int
    seed: int
    events: tuple[Interaction, ...]


def pair_fold(actor, target, seed):
    """Return 1 or 2 from a seeded hash of the unordered dyad."""
    first, second = sorted((actor, target))
    key = f"{seed}:{first}:{second}".encode("ascii")
    return 1 + (blake2b(key, digest_size=1, person=b"wtad-rq3-fold").digest()[0] & 1)


def split_folds(events, seed):
    groups = {1: [], 2: []}
    assignments = {}
    for edge in events:
        pair = (min(edge.actor, edge.target), max(edge.actor, edge.target))
        if pair not in assignments:
            assignments[pair] = pair_fold(*pair, seed)
        groups[assignments[pair]].append(edge)
    return tuple(Fold(number, seed, tuple(events)) for number, events in groups.items())


def _tie_key(node, seed):
    return blake2b(f"{seed}:{node}".encode("ascii"), digest_size=16, person=b"wtad-rq3-tie").digest()


def _ordered_links(fold, positions):
    return sorted({(positions[e.actor], positions[e.target], e.layer) for e in fold.events})


def _endpoints(links):
    return np.array([(actor, target) for actor, target, _ in links], dtype=np.intp).reshape(-1, 2).T


def _crossing(links, sides):
    return [(a, b, layer) for a, b, layer in links if sides[a] != sides[b]]


def _partners(crossing, size):
    pairs = {(min(a, b), max(a, b)) for a, b, _ in crossing}
    return np.bincount([node for pair in pairs for node in pair], minlength=size)


def _descending(scores):
    return np.argsort(-scores, kind="stable")


@dataclass(frozen=True)
class Training:
    accounts: tuple[int, ...]
    sides: tuple[str, ...]
    links: list
    in_degree: np.ndarray
    out_degree: np.ndarray
    cross_partners: np.ndarray
    bridge_order: np.ndarray

    @property
    def total_degree(self):
        return self.in_degree + self.out_degree


def rank_training(fold, labels):
    """Fit the account order using only the supplied training fold and fixed labels."""
    assert fold.number in (1, 2)
    training_pairs = {(min(e.actor, e.target), max(e.actor, e.target)) for e in fold.events}
    assert all(pair_fold(*pair, fold.seed) == fold.number for pair in training_pairs), "Foreign dyad in training fold"
    keys = {node: _tie_key(node, fold.seed) for node in labels}
    assert len(set(keys.values())) == len(keys), "Seeded account hash collision"
    accounts = tuple(sorted(labels, key=keys.__getitem__))
    sides = tuple(labels[node] for node in accounts)
    positions = {node: i for i, node in enumerate(accounts)}
    links = _ordered_links(fold, positions)
    actors, targets = _endpoints(links)
    size = len(accounts)
    partners = _partners(_crossing(links, sides), size)
    return Training(accounts, sides, links, np.bincount(targets, minlength=size),
                    np.bincount(actors, minlength=size), partners, _descending(partners))


def prepare_folds(interactions, stance, *, seed, layers=LAYERS, cohort=None):
    """Use the RQ1 interfaces and a cohort defined independently of fold activity."""
    layers = tuple(layers)
    if not layers or len(set(layers)) != len(layers) or set(layers).difference(LAYERS):
        raise ValueError(f"Select distinct layers from {LAYERS}")
    eligible, labels, _ = prepare_inputs(interactions, stance)
    if cohort is not None:
        cohort = set(cohort)
        if not cohort.issubset(labels):
            raise ValueError("Each cohort account requires a binary stance label")
        labels = {node: side for node, side in labels.items() if node in cohort}
    events = (edge for layer in layers for edge in eligible[layer]
              if edge.actor in labels and edge.target in labels)
    return split_folds(events, seed), labels


def _budget(size, percent):
    return (size * percent + 99) // 100


def matching_cells(training, selected):
    """Return candidate pools and quotas with a fixed side count per draw."""
    side_cells = defaultdict(lambda: defaultdict(list))
    for i, (side, indeg, outdeg) in enumerate(zip(training.sides, training.in_degree, training.out_degree, strict=True)):
        side_cells[side][int(indeg).bit_length(), int(outdeg).bit_length()].append(i)
    selected = set(selected)
    cells = []
    coarsened = sparse = 0
    levels = {}
    for side, base in side_cells.items():
        quotas = {key: sum(i in selected for i in pool) for key, pool in base.items()}
        sparse += sum(len(base[key]) < 2 * count for key, count in quotas.items())
        level = 0
        while True:
            groups = defaultdict(list)
            for indeg, outdeg in base:
                groups[indeg >> level, outdeg >> level].append((indeg, outdeg))
            sizes = [sum(len(base[key]) for key in group) for group in groups.values()]
            counts = [sum(quotas[key] for key in group) for group in groups.values()]
            if len(groups) == 1 or all(size >= 2 * count for size, count in zip(sizes, counts, strict=True)):
                break
            level += 1
        levels[side] = level
        for group, count in zip(groups.values(), counts, strict=True):
            if count:
                cells.append((np.array([i for key in group for i in base[key]], dtype=np.intp), count))
                if len(group) > 1:
                    coarsened += sum(quotas[key] > 0 for key in group)
    return cells, {"initial_sparse_target_cells": sparse, "coarsened_target_cells": coarsened,
                   "final_target_cells": len(cells), "coarsening_level_by_side": levels}


def _matched_retention(cells, actors, targets, size, draws, rng):
    retained = np.empty(draws)
    for start in range(0, draws, 32):
        stop = min(start + 32, draws)
        removed = np.zeros((stop - start, size), dtype=bool)
        for pool, count in cells:
            if count == 1:
                removed[np.arange(stop - start), rng.choice(pool, size=stop - start)] = True
            else:
                for row in removed:
                    row[rng.choice(pool, size=count, replace=False)] = True
        retained[start:stop] = 1 - (removed[:, actors] | removed[:, targets]).mean(axis=1)
    return retained


def removal_curve(training, crossing, draws, rng, *, candidate_pools=None):
    actors, targets = _endpoints(crossing)
    size = len(training.accounts)
    high_degree = _descending(training.total_degree)

    def retention(accounts):
        if not len(actors):
            return None
        removed = np.zeros(size, dtype=bool)
        removed[accounts] = True
        return 1 - (removed[actors] | removed[targets]).mean()

    rows = []
    for percent in PERCENTAGES:
        count = _budget(size, percent)
        targeted = training.bridge_order[:count]
        cells, coarsening = (matching_cells(training, targeted) if candidate_pools is None
                             else candidate_pools[percent])
        samples = (_matched_retention(cells, actors, targets, size, draws, rng)
                   if len(actors) else np.full(draws, np.nan))
        rows.append({
            "removed_percent": percent,
            "removed_count": count,
            "targeted_retained_share": retention(targeted),
            "high_degree_retained_share": retention(high_degree[:count]),
            "matched_random": {
                **interval_summary(samples, draws),
                "mean": float(samples.mean()) if len(actors) else None,
                **coarsening,
            },
        })
    return rows


def projection(training):
    graph = nx.Graph()
    graph.add_nodes_from(range(len(training.accounts)))
    graph.add_edges_from((a, b) for a, b, _ in training.links)
    return graph


def betweenness(graph, seed, *, sources=BETWEENNESS_SOURCES, exact_limit=EXACT_BETWEENNESS_LIMIT):
    if sources < 2:
        raise ValueError("Use at least two betweenness sources")
    k = sources if len(graph) > max(exact_limit, sources) else None
    scores = nx.betweenness_centrality(graph, k=k, seed=seed)
    return np.array([scores[node] for node in graph]), k if k is not None else len(graph)


def rank_statistics(scores, outcome, count):
    """Use Spearman midranks and overlap with the held-out top-k set."""
    columns = np.column_stack([scores, outcome])
    ranks = rankdata(columns, axis=0)
    centered = ranks - ranks.mean(axis=0)
    predictors, observed = centered[:, :-1], centered[:, -1]
    scale = np.sqrt((predictors ** 2).sum(axis=0) * (observed ** 2).sum())
    correlations = np.divide(np.einsum("ij,i->j", predictors, observed), scale,
                             out=np.full(scores.shape[1], np.nan), where=scale > 0)
    precision = np.full(scores.shape[1], np.nan)
    if count and outcome.any():
        best = np.zeros(len(outcome), dtype=bool)
        best[_descending(outcome)[:count]] = True
        precision = best[np.argsort(-scores, axis=0, kind="stable")[:count]].mean(axis=0)
    return correlations, precision


def predictor_report(training, outcome, draws, rng, seed):
    graph = projection(training)
    centrality, sources = betweenness(graph, seed)
    names = ("total_degree", "k_shell", "betweenness")
    cores = nx.core_number(graph)
    scores = np.column_stack([training.total_degree, [cores[node] for node in graph], centrality])
    size = len(outcome)
    count = _budget(size, 5)
    point = rank_statistics(scores, outcome, count) if size else np.full((2, len(names)), np.nan)
    samples = np.full((draws, 2, len(names)), np.nan)
    if size:
        for draw in range(draws):
            sample = np.sort(rng.integers(size, size=size))
            samples[draw] = rank_statistics(scores[sample], outcome[sample], count)
    return {
        "projection": PROJECTION,
        "projection_edges": graph.number_of_edges(),
        "betweenness_sources": sources,
        "betweenness_exact": sources == size,
        "top_k": count,
        "predictors": {
            name: {
                statistic: {"estimate": float(point[i][j]) if np.isfinite(point[i][j]) else None,
                            **interval_summary(samples[:, i, j], draws)}
                for i, statistic in enumerate(("spearman", "top_k_precision"))
            }
            for j, name in enumerate(names)
        },
    }


def order_rngs(seed, training_number):
    return tuple(np.random.default_rng(child) for child in np.random.SeedSequence([seed, training_number]).spawn(2))


def evaluate_order(training_fold, held_out_fold, labels, *, random_draws=500, bootstrap_draws=500):
    if random_draws < 1 or bootstrap_draws < 0:
        raise ValueError("Require positive matched draws and nonnegative bootstrap draws")
    training = rank_training(training_fold, labels)
    assert training_fold.number != held_out_fold.number and training_fold.seed == held_out_fold.seed
    positions = {node: i for i, node in enumerate(training.accounts)}
    crossing = _crossing(_ordered_links(held_out_fold, positions), training.sides)
    random_rng, bootstrap_rng = order_rngs(training_fold.seed, training_fold.number)
    result = {
        "training_fold": training_fold.number,
        "evaluation_fold": held_out_fold.number,
        "original_crossing_links": len(crossing),
        "removal_curve": removal_curve(training, crossing, random_draws, random_rng),
    }
    if bootstrap_draws:
        result["who_bridges"] = predictor_report(training, _partners(crossing, len(labels)),
                                                 bootstrap_draws, bootstrap_rng, training_fold.seed)
    return result


def _concentration(counts, percentages):
    ranked = np.sort(np.array(list(counts.values()), dtype=np.int64))[::-1]
    cumulative = np.r_[0, ranked.cumsum()]
    size, total = len(ranked), int(cumulative[-1])
    gini = share(int(ranked @ (size - 1 - 2 * np.arange(size))), size * total)
    return {"accounts": size, "gini": gini,
            "top_share": [share(int(cumulative[_budget(size, pct)]), total) for pct in percentages]}


def concentration_report(folds, labels, layers, seed):
    """Describe crossing counts in both folds, independent of all training rankings."""
    layer_pairs = {layer: set() for layer in layers}
    for fold in folds:
        for edge in fold.events:
            if labels[edge.actor] != labels[edge.target]:
                layer_pairs[edge.layer].add((edge.actor, edge.target))
    pooled = Counter(pair for pairs in layer_pairs.values() for pair in pairs)
    scopes = {**layer_pairs, "pooled": list(pooled.elements()),
              "pairs_in_multiple_layers": [pair for pair, count in pooled.items() if count > 1]}
    percentages = (0, 1, 2, 5, 10, *range(15, 101, 5))
    report = {
        "top_percent": percentages,
        "account_denominator": "accounts with at least one crossing in the given role and scope",
        "pooled_unit": LINK_UNIT,
        "pair_overlap_unit": "distinct directed pair observed in at least two selected layers, counted once",
        "account_overlap_unit": "pooled crossing link share held by accounts in the role's top group in every selected layer",
        "scopes": {},
        "top_accounts_in_every_layer": {},
    }
    tie_keys = {node: _tie_key(node, seed) for node in labels}
    for role, index in (("senders", 0), ("recipients", 1)):
        counts = {name: Counter(pair[index] for pair in pairs) for name, pairs in scopes.items()}
        for name, tally in counts.items():
            scope = report["scopes"].setdefault(name, {"crossing_pairs": len(scopes[name])})
            scope[role] = _concentration(tally, percentages)
        if len(layers) > 1:
            per_layer = [sorted(counts[layer], key=lambda node: (-counts[layer][node], tie_keys[node]))
                         for layer in layers]
            shared = [set.intersection(*(set(order[:_budget(len(order), pct)]) for order in per_layer))
                      for pct in percentages]
            report["top_accounts_in_every_layer"][role] = {
                "accounts": [len(nodes) for nodes in shared],
                "pooled_pair_share": [share(sum(counts["pooled"][node] for node in nodes), len(scopes["pooled"]))
                                      for nodes in shared],
            }
    return report


def analyze(interactions, stance, *, seed, layers=LAYERS, cohort=None, random_draws=500, bootstrap_draws=500):
    """Run both held-out orders on row mappings from the existing data interface."""
    layers = tuple(layers)
    folds, labels = prepare_folds(interactions, stance, seed=seed, layers=layers, cohort=cohort)
    return analyze_folds(folds, labels, layers, random_draws=random_draws, bootstrap_draws=bootstrap_draws)


def analyze_folds(folds, labels, layers=LAYERS, *, random_draws=500, bootstrap_draws=500):
    return {
        "interpretation": BRIDGE_NOTE,
        "seed": folds[0].seed,
        "layers": layers,
        "eligible_accounts": len(labels),
        "crossing_link_unit": LINK_UNIT,
        "degree_unit": "in-degree plus out-degree on distinct directed pairs per layer in training",
        "crossing_partner_unit": "distinct opposite-side accounts in either direction across selected layers",
        "matching_rule": MATCHING_RULE,
        "budget_rule": "round up the percentage of the eligible cohort",
        "cohort_rule": "fixed supplied A/B cohort, or every binary-labelled account by default, including isolates",
        "bootstrap_rule": "paired account resampling with replacement, recomputing midranks and top-k membership",
        "top_k_rule": "top 5% of the eligible cohort rounded up; break score ties by seeded account hash",
        "fold_orders": [evaluate_order(a, b, labels, random_draws=random_draws, bootstrap_draws=bootstrap_draws)
                        for a, b in (folds, folds[::-1])],
        "concentration": concentration_report(folds, labels, layers, folds[0].seed),
    }


def run_real(topic=None, stance=None, *, project=PROJECT_ROOT, command="python -m wtad rq3 --real"):
    from .analysis_inputs import ANALYSIS_CONFIGS, require_analysis_inputs
    from .pass1_state import write_json
    from .results_manifest import generation_record

    source = require_analysis_inputs(topic, stance, project=project, require_g2=True)
    rows = list(source.interaction_rows())
    stance_rows = source.stance_rows()
    eligible, _, _ = prepare_inputs(rows, stance_rows)
    cohort = cohort_variants(eligible)["common"][LAYERS[0]]
    result = analyze(rows, stance_rows, seed=SEED, cohort=cohort)
    curves = [row["removal_curve"] for row in result["fold_orders"]]
    result["replicating_budgets_percent"] = [
        first["removed_percent"] for first, second in zip(*curves, strict=True)
        if all(row["matched_random"]["interval95"] is not None and row["targeted_retained_share"] is not None
               and row["targeted_retained_share"] < row["matched_random"]["interval95"][0]
               for row in (first, second))
    ]
    output = project / "results/rq3.json"
    output.parent.mkdir(exist_ok=True)
    write_json(output, {"synthetic": False, "topic": source.topic, "generation": generation_record(
        project, command, config_names=ANALYSIS_CONFIGS, **source.provenance), **result})
    print(f"results/rq3.json ({source.topic})")
