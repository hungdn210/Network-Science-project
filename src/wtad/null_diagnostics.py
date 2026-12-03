"""Run and plot diagnostics for a synthetic heavy-tailed directed layer."""

from dataclasses import asdict
import json
from pathlib import Path
import platform
from time import perf_counter

import numba
import numpy as np

from .config import PROJECT_ROOT
from .figure_output import save_figure
from .null_config import DiagnosticSettings, NullStream, load_nulls, null_rng
from .null_reporting import autocorrelations, cross_share_chains, summarize_layer
from .nulls import DirectedGraph, _PairChain, sample_pair_null
from .pass1_state import file_sha256, read_json, write_json


RESULT_FILE = "results/null_diagnostics_synthetic.json"
FIGURE_STEM = "figures/null_diagnostics_synthetic"


def synthetic_graph(nodes: int, arcs: int, rng: np.random.Generator,
                    settings: DiagnosticSettings) -> DirectedGraph:
    """Draw simple arcs using independent capped Pareto sender and recipient weights."""
    minority = round(nodes * settings.minority_share)
    if (not 0 < minority < nodes or not 0 <= arcs <= nodes * (nodes - 1)
            or not 0 < settings.within_side_probability < 1
            or settings.pareto_shape <= 0 or settings.max_weight < 1):
        raise ValueError("Synthetic graph requires two sides and a feasible arc count")
    sides = np.zeros(nodes, dtype=np.uint8)
    sides[-minority:] = 1
    sender, recipient = np.minimum(1 + rng.pareto(settings.pareto_shape, (2, nodes)),
                                   settings.max_weight)
    sender /= sender.sum()
    groups = (np.flatnonzero(sides == 0), np.flatnonzero(sides == 1))
    weights = tuple(recipient[ids] / recipient[ids].sum() for ids in groups)
    keys = np.empty(0, dtype=np.int64)
    while len(keys) < arcs:
        remaining = arcs - len(keys)
        a = rng.choice(nodes, remaining, p=sender)
        b = np.empty(remaining, dtype=np.int64)
        target_side = sides[a] ^ (rng.random(remaining) >= settings.within_side_probability)
        for code, (ids, probabilities) in enumerate(zip(groups, weights)):
            select = target_side == code
            b[select] = rng.choice(ids, int(select.sum()), p=probabilities)
        usable = a != b
        keys = np.union1d(keys, a[usable] * nodes + b[usable])
    return DirectedGraph(np.column_stack((keys // nodes, keys % nodes)), sides)


def _graph_summary(graph):
    nodes = len(graph.side_codes)
    out_degree = np.bincount(graph.arcs[:, 0], minlength=nodes)
    in_degree = np.bincount(graph.arcs[:, 1], minlength=nodes)
    return {
        "nodes": nodes,
        "arcs": len(graph.arcs),
        "side_counts": np.bincount(graph.side_codes, minlength=2).tolist(),
        "outdegree_median_p99_max": np.quantile(out_degree, [0.5, 0.99, 1]).tolist(),
        "indegree_median_p99_max": np.quantile(in_degree, [0.5, 0.99, 1]).tolist(),
        "observed_share": graph.cross_share,
        "observed_cells_aa_ab_ba_bb": graph.cells,
    }


def _rates(proposed, accepted):
    return {
        move: {"proposed": n, "accepted": k, "rate": k / n if n else None}
        for move, n, k in zip(("switch", "triangle"), proposed, accepted)
    }


def _provenance(project):
    files = (
        "config/nulls.toml", "config/project.toml", "pyproject.toml", "uv.lock", "src/wtad/cli.py",
        "src/wtad/null_config.py", "src/wtad/nulls.py", "src/wtad/null_reporting.py",
        "src/wtad/null_diagnostics.py",
    )
    return {
        "sha256": {name: file_sha256(project / name) for name in files},
        "software": {"python": platform.python_version(), "numpy": np.__version__,
                     "numba": numba.__version__},
    }


def run_synthetic_diagnostics(project: Path = PROJECT_ROOT) -> dict:
    settings = load_nulls(project)
    diagnostics = settings.diagnostics
    graph = synthetic_graph(diagnostics.nodes, diagnostics.arcs,
                            null_rng(settings.seed, NullStream.SYNTHETIC), diagnostics)
    provenance = _provenance(project)
    draws = list(sample_pair_null(graph, settings, track_overlap=True, include_warmup=True))
    correlations = autocorrelations(cross_share_chains(draws), diagnostics.acf_lags)
    chains = []
    for index, acf in enumerate(correlations):
        chain = [draw for draw in draws if draw.chain == index]
        last = chain[-1]
        chains.append({
            "chain": index,
            "seed_spawn_key": [int(NullStream.PAIR), index],
            "acceptance": _rates(last.move_proposed, last.move_accepted),
            "proposals": [draw.proposals for draw in chain],
            "overlap": [draw.overlap for draw in chain],
            "warmup": [draw.warmup for draw in chain],
            "cross_share": [draw.cross_share for draw in chain],
            "cells_aa_ab_ba_bb": [draw.cells for draw in chain],
            "acf": acf,
        })
    moves = ("switch", "triangle")
    proposed, accepted = ([sum(chain["acceptance"][move][field] for chain in chains)
                           for move in moves] for field in ("proposed", "accepted"))
    result = {
        "configuration": asdict(settings),
        "provenance": provenance,
        "graph": _graph_summary(graph),
        "acceptance": _rates(proposed, accepted),
        "summary": summarize_layer("synthetic", graph.cross_share, draws, diagnostics),
        "chains": chains,
    }
    destination = project / RESULT_FILE
    destination.parent.mkdir(parents=True, exist_ok=True)
    write_json(destination, result)
    return result


def benchmark_throughput(project: Path = PROJECT_ROOT) -> dict:
    settings = load_nulls(project)
    diagnostics = settings.diagnostics
    graph = synthetic_graph(diagnostics.benchmark_nodes, diagnostics.benchmark_arcs,
                            null_rng(settings.seed, NullStream.BENCHMARK), diagnostics)
    chain = _PairChain(graph, null_rng(settings.seed, NullStream.BENCHMARK, 1),
                       settings.pair.triangle_probability, track_overlap=False)
    chain.advance(len(graph.arcs))  # Compile and prime the chain before timing.
    proposed, accepted = chain.proposed.copy(), chain.accepted.copy()
    proposals = diagnostics.benchmark_sweeps * len(graph.arcs)
    start = perf_counter()
    chain.advance(proposals)
    seconds = perf_counter() - start
    return {
        "graph": _graph_summary(graph),
        "proposals": proposals,
        "seconds": seconds,
        "proposals_per_second": proposals / seconds,
        "acceptance": _rates((chain.proposed - proposed).tolist(), (chain.accepted - accepted).tolist()),
        "overlap_tracking": False,
    }


def draw_synthetic_figures(project: Path = PROJECT_ROOT) -> None:
    """Draw every panel from the saved aggregate result."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    result = read_json(project / RESULT_FILE)
    graph = result["graph"]
    configuration = result["configuration"]["pair"]
    fig, (overlap, trace, acf) = plt.subplots(3, 1, figsize=(9, 8), layout="constrained")
    fig.suptitle(f"Fixed-degree null on a synthetic layer with {graph['arcs']:,} arcs")
    for chain in result["chains"]:
        index = chain["chain"]
        steps = np.asarray(chain["proposals"]) / graph["arcs"]
        overlap.plot(steps, chain["overlap"], label=f"Chain {index + 1}", lw=1)
        retained = ~np.asarray(chain["warmup"])
        trace.plot(steps[retained], np.asarray(chain["cross_share"])[retained], lw=0.8)
        if chain["acf"] is not None:
            acf.plot(chain["acf"], lw=1)
    overlap.axvline(configuration["warmup_sweeps"], color="0.45", ls="--", lw=0.8)
    overlap.set(xlabel="Proposals per arc (log scale after 1)", ylabel="Starting arcs retained")
    overlap.set_xscale("symlog", linthresh=1)
    overlap.yaxis.set_major_formatter(PercentFormatter(1))
    overlap.legend(loc="best", ncol=4, frameon=False)
    trace.set(xlabel="Proposals per arc", ylabel="Cross-side share")
    trace.yaxis.set_major_formatter(PercentFormatter(1))
    acf.axhline(0, color="0.45", lw=0.8)
    acf.set(xlabel="Lag in retained draws", ylabel="Autocorrelation")
    destination = project / FIGURE_STEM
    destination.parent.mkdir(parents=True, exist_ok=True)
    save_figure(fig, destination.with_suffix(".png"), dpi=160)
    save_figure(fig, destination.with_suffix(".pdf"))
    plt.close(fig)


def run_diagnostics_target(*, benchmark=False, figures_only=False) -> None:
    if benchmark:
        print(json.dumps(benchmark_throughput(), sort_keys=True))
        return
    if not figures_only:
        start = perf_counter()
        result = run_synthetic_diagnostics()
        summary = {key: result[key] for key in ("graph", "acceptance", "summary")}
        print(json.dumps(summary | {"elapsed_seconds": perf_counter() - start}, sort_keys=True))
        print(RESULT_FILE)
    draw_synthetic_figures()
    print(f"{FIGURE_STEM}.png and {FIGURE_STEM}.pdf")
