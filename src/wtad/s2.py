"""Twitter 2010 supporting benchmark using the shared RQ1 estimators."""

from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from io import TextIOWrapper
from time import perf_counter
from zipfile import ZipFile

from .conover import (ARCHIVE_NAME, DATA_DIRECTORY, DOI, LAYERS, RELEASE_FILES, holdout_labels, release_directory,
                      largest_component, published_components, read_edges, read_nodes, verify_file)
from .config import PROJECT_ROOT, load_project
from .inference import fit_pooled, layer_observations, pooled_contrast
from .null_config import load_nulls
from .null_reporting import autocorrelations, cross_share_chains, summarize_layer
from .nulls import DirectedGraph, sample_event_null, sample_pair_null, stub_crossing_share
from .pass1_state import read_json, write_json
from .rq1 import SIDES, directed_mixing, distinct_pairs, prepare_inputs

RESULT = "results/s2_twitter2010.json"
FIGURE = "figures/s2_twitter2010.png"
# An et al. (2024), Table 1, direct reactions to original posts. The
# denominator sums all four partisan cells in each layer.
PUBLISHED_COMPARISON = {
    layer: {"crossing": crossing, "total": total, "cross_share": crossing / total}
    for layer, crossing, total in (
        ("retweet", 230_614 + 546_706, 43_186_941),
        ("quote", 157_367 + 418_280, 3_950_943),
        ("reply", 237_716 + 477_637, 2_862_223),
    )
}


def aggregate_layers(events_by_layer, labels):
    rows = ({"actor": row.actor, "target_author": row.target, "layer": layer, "target_post_id": None}
            for layer, rows in events_by_layer.items() for row in rows)
    stance = ({"user": node, "side": side} for node, side in labels.items() if side in SIDES)
    eligible, binary_labels, attrition = prepare_inputs(rows, stance, layers=LAYERS)
    result = {
        layer: {
            "attrition": attrition[layer],
            "events": directed_mixing(((row.actor, row.target) for row in edges), binary_labels),
            "pairs": directed_mixing(distinct_pairs(edges), binary_labels),
        }
        for layer, edges in eligible.items()
    }
    return result, eligible, binary_labels


def _read_scope(archive, scope):
    with TextIOWrapper(archive.open(f"{scope}.nodes"), encoding="utf-8") as stream:
        labels = read_nodes(stream)
    with TextIOWrapper(archive.open(f"{scope}.edgelist"), encoding="utf-8") as stream:
        events = read_edges(stream)
    return events, labels


def _utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def _holdout(events, published):
    retweets = [row for row in events if row.layer == "retweet"]
    cutoff = min(row.timestamp for row in retweets) + 21 * 86_400
    graph = largest_component((row for row in retweets if row.timestamp < cutoff), weighted=True)
    groups = holdout_labels(graph)
    same_users = {node: published[node] for node in groups if published[node] in SIDES}
    agreement = sum(SIDES[groups[node]] == side for node, side in same_users.items()) / len(same_users)
    aligned = SIDES if agreement >= 0.5 else SIDES[::-1]
    labels = {node: aligned[group] for node, group in groups.items()}
    late = {layer: [] for layer in LAYERS}
    for row in events:
        if row.timestamp >= cutoff:
            late[row.layer].append(row)
    return {
        "cutoff_utc": _utc(cutoff),
        "labelled_accounts": len(labels),
        "agreement_with_published": max(agreement, 1 - agreement),
        "early_retweet_labels": aggregate_layers(late, labels)[0],
        "published_labels_same_accounts": aggregate_layers(late, same_users)[0],
    }


def reproduce_pilot(path):
    """Reproduce the published-label layers and the pilot's temporal hold-out."""
    with ZipFile(path) as archive:
        published = {layer: _read_scope(archive, layer) for layer in LAYERS}
        combined, labels = _read_scope(archive, "all")

    components = published_components(combined, labels, published)
    result, eligible, binary_labels = aggregate_layers(components, labels)
    for layer, (rows, local_labels) in published.items():
        observed = aggregate_layers({layer: rows}, local_labels)[0][layer]
        if result[layer] != observed:
            raise ValueError(f"RQ1 mixing differs between the released and shared {layer} indices")
        result[layer]["labels_in_file"] = dict(sorted(Counter(local_labels.values()).items()))

    timestamps = [row.timestamp for rows, _ in published.values() for row in rows]
    return {
        "benchmark": "Conover et al. (2011), Twitter 2010",
        "source_doi": DOI,
        "sides": {"A": "left", "B": "right"},
        "period_utc": [_utc(min(timestamps)), _utc(max(timestamps))],
        "published_labels": result,
        "holdout": _holdout(combined, labels),
    }, eligible, binary_labels


def _null_report(layer, graph, draws, settings, moves):
    draws = list(draws)
    summary = summarize_layer(layer, graph.cross_share, draws, settings)
    aa, ab, ba, bb = graph.cells
    total = aa + ab + ba + bb
    out_a, in_a = (aa + ab) / total, (aa + ba) / total
    final_draws = {draw.chain: draw for draw in draws}
    chains = []
    acfs = autocorrelations(cross_share_chains(draws), settings.acf_lags)
    for draw, acf in zip(final_draws.values(), acfs, strict=True):
        acceptance = {}
        for move, proposed, accepted in zip(moves, draw.move_proposed, draw.move_accepted, strict=True):
            acceptance[move] = {"proposed": proposed, "accepted": accepted,
                                "rate": accepted / proposed if proposed else None}
        chains.append({"chain": draw.chain, "acceptance": acceptance, "acf": acf})
    return summary | {
        "uncalibrated": summary["interval_status"] != "calibrated",
        "stub_benchmark": {"out_share_a": out_a, "in_share_a": in_a,
                           "cross_share": stub_crossing_share(out_a, in_a)},
        "chains": chains,
    }


def _add_inference(result, eligible, labels, settings, sesoi):
    pairs = {layer: sorted(distinct_pairs(rows)) for layer, rows in eligible.items()}
    events = {layer: [(row.actor, row.target) for row in rows] for layer, rows in eligible.items()}
    result["null_settings"] = {
        "seed": settings.seed,
        "pair": asdict(settings.pair),
        "event": {"method": "switch", **asdict(settings.event)},
        "diagnostics": {"min_ess": settings.diagnostics.min_ess, "max_rhat": settings.diagnostics.max_rhat,
                        "interval_mass": settings.diagnostics.interval_mass, "acf_lags": settings.diagnostics.acf_lags},
    }
    contrast = {"sesoi_pp": sesoi}
    for unit, arcs_by_layer in (("pairs", pairs), ("events", events)):
        endpoints, codes, crossing = layer_observations(arcs_by_layer, labels, layers=LAYERS)
        fit = fit_pooled(endpoints, codes, crossing, layer_count=len(LAYERS))
        contrast[unit] = pooled_contrast(fit, 1, 0, sesoi, measurement_adequate=True) | {
            "nodes": int(fit.nodes), "wald_df": int(fit.nodes - 1),
        }
        for layer, arcs in arcs_by_layer.items():
            graph = DirectedGraph.from_labeled_arcs(arcs, labels)
            if unit == "pairs":
                draws = sample_pair_null(graph, settings)
                moves = ("switch", "triangle")
            else:
                draws = sample_event_null(graph, settings, method="switch")
                moves = ("switch", "three_stub_rotation")
            report = _null_report(layer, graph, draws, settings.diagnostics, moves)
            result["published_labels"][layer][unit]["null"] = report
            print(f"{layer} {unit}: R-hat {report['rhat']:.4f}, ESS {report['ess']:.1f}, "
                  f"{report['interval_status']}", flush=True)
    result["mention_minus_retweet"] = contrast


def draw_figure(project=PROJECT_ROOT):
    """Plot the observed shares and their benchmarks from the saved S2 JSON."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    result = read_json(project / RESULT)["published_labels"]
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.55), sharey=True, layout="constrained")
    fig.suptitle("Cross-side interaction on Twitter in 2010", fontweight="bold")
    for ax, unit, title in zip(axes, ("pairs", "events"), ("Distinct directed pairs", "Interaction events")):
        for y, layer in enumerate(LAYERS):
            row = result[layer][unit]
            null = row["null"]
            center = null["null_mean"]
            if null["null_interval"] is not None:
                ax.hlines(y, *null["null_interval"], color="#006d77", linewidth=2)
            ax.plot(center, y, "D", color="#006d77", label="Matched null" if y == 0 else None)
            ax.plot(null["stub_benchmark"]["cross_share"], y + 0.14, "|", color="#616a72", markersize=9,
                    label="Analytic stub" if y == 0 else None)
            ax.plot(row["cross_share"], y, "o", color="#aa4a1f", label="Observed" if y == 0 else None)
            ax.annotate(f"{row['cross_share']:.1%}", (row["cross_share"], y), xytext=(0, 9),
                        textcoords="offset points", ha="center", color="#893b1a")
        ax.set(title=title, xlim=(0, 0.55), ylim=(-0.5, 1.52), xlabel="Cross-side share")
        ax.set_yticks([0, 1], ["Retweets", "Mentions / replies"])
        ax.xaxis.set_major_formatter(PercentFormatter(1))
        ax.grid(axis="x", color="#e4e8e9")
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(axis="y", length=0)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncols=3, frameon=False)
    destination = project / FIGURE
    destination.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(destination, dpi=180)
    plt.close(fig)


def run_s2(project=PROJECT_ROOT):
    start = perf_counter()
    archive = release_directory(DATA_DIRECTORY) / ARCHIVE_NAME
    verified = verify_file(archive, ARCHIVE_NAME, *RELEASE_FILES[ARCHIVE_NAME])
    result, eligible, labels = reproduce_pilot(archive)
    result["published_comparison"] = PUBLISHED_COMPARISON
    result["archive"] = {"name": ARCHIVE_NAME, **verified}
    for layer, row in result["published_labels"].items():
        print(f"{layer}: {row['events']['total']:,} events, {row['pairs']['total']:,} directed pairs, "
              f"{row['events']['cross_share']:.4%} crossing events", flush=True)
    project_settings = load_project(project)
    _add_inference(result, eligible, labels, load_nulls(project),
                   project_settings["inference"]["sesoi_percentage_points"])
    destination = project / RESULT
    destination.parent.mkdir(parents=True, exist_ok=True)
    write_json(destination, result)
    draw_figure(project)
    print(f"Wrote {RESULT} and {FIGURE} in {perf_counter() - start:.2f} s")
