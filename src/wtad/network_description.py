"""Describe the Pass 2 common cohort using only pre-label topology."""

from collections import Counter
from pathlib import Path
import re
from statistics import mean, median
from tempfile import TemporaryDirectory

import networkx as nx
import pyarrow as pa
from pyarrow.parquet import ParquetFile

from .analysis_inputs import require_retained_interfaces
from .config import PROJECT_ROOT, load_paths
from .figure_output import save_figure
from .pass1_state import run_lock, write_json
from .pass2_text import TOPICS
from .report_figures import BLUE, COLUMN_WIDTH, ORANGE, REPORT_STYLE, TOPIC_NAMES
from .results_manifest import generation_record
from .rq1 import Interaction, LAYERS, cohort_variants, induce, share

INTERACTIONS = {
    **dict.fromkeys(("actor", "target_author", "target_post_id", "time", "source_post_id"), pa.int64()),
    **dict.fromkeys(("layer", "time_kind"), pa.string()),
    "flags": pa.list_(pa.string()),
    "late_target": pa.bool_(),
}
USERS = {
    **dict.fromkeys(("user", "authored_english_posts", "authored_topical_posts", "outgoing_events",
                     "incoming_events", "replies_sent", "quotes_sent", "reposts_sent", "replies_received",
                     "quotes_received", "reposts_received", "evidence_posts"), pa.int64()),
    "evidence_post_ids": pa.list_(pa.int64()),
}


def _check_schema(file, allowed, required):
    schema = file.schema_arrow
    names = set(schema.names)
    metadata = file.metadata.metadata or {}
    if (not set(required) <= names or len(names) != len(schema)
            or metadata.keys() - {b"ARROW:schema"} or schema.metadata
            or any(field.type != allowed.get(field.name) or field.metadata for field in schema)):
        raise ValueError("Unexpected fields, types or metadata in the pre-label interfaces.")


def _degree_summary(degrees):
    return {
        "mean": mean(degrees) if degrees else None,
        "median": median(degrees) if degrees else None,
        "max": max(degrees, default=None),
        "frequency": dict(Counter(degrees)),
    }


def _summarize(induced):
    weights = {layer: Counter((edge.actor, edge.target) for edge in edges)
               for layer, edges in induced.items()}
    occurrences = Counter(pair for pairs in weights.values() for pair in pairs)
    layers = {}
    for layer, pairs in weights.items():
        graph = nx.DiGraph()
        graph.add_weighted_edges_from((actor, target, count) for (actor, target), count in pairs.items())
        active = graph.number_of_nodes()
        layers[layer] = {
            "active_accounts": active,
            "directed_pairs": len(pairs),
            "events": pairs.total(),
            "reciprocity": share(sum((target, actor) in pairs for actor, target in pairs), len(pairs)),
            "largest_weak_component_share": share(max(map(len, nx.weakly_connected_components(graph)), default=0),
                                                  active),
            "in_degree": _degree_summary([degree for _, degree in graph.in_degree(weight="weight")]),
            "out_degree": _degree_summary([degree for _, degree in graph.out_degree(weight="weight")]),
            "cross_layer_pair_share": share(sum(occurrences[pair] > 1 for pair in pairs), len(pairs)),
        }
    return layers, share(sum(count > 1 for count in occurrences.values()), len(occurrences))


def _ccdf(frequency):
    """Return positive integer thresholds and Pr(degree >= threshold) among active accounts."""
    ordered = sorted((int(degree), count) for degree, count in frequency.items())
    total = sum(frequency.values())
    remaining = total
    x, y = [], []
    cutoff = 1
    for degree, count in ordered:
        if degree > 0:
            x.append(cutoff)
            y.append(remaining / total)
            cutoff = degree + 1
        remaining -= count
    if x and x[-1] < cutoff - 1:
        x.append(cutoff - 1)
        y.append(y[-1])
    return x, y


def _draw(result, destination):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with matplotlib.rc_context(REPORT_STYLE):
        figure, axes = plt.subplots(3, 1, figsize=(COLUMN_WIDTH, 5.25), sharex=True, sharey=True,
                                    layout="constrained")
        try:
            figure.suptitle(TOPIC_NAMES[result["topic"]], weight="bold")
            figure.supylabel("Share of active accounts", size=9)
            for axis, layer in zip(axes, ("reply", "repost", "quote"), strict=True):
                data = result["layers"][layer]
                axis.set_title(layer.title(), loc="left")
                axis.set(xscale="log", yscale="log")
                for direction, color, linestyle in (("in", BLUE, "-"), ("out", ORANGE, "--")):
                    x, y = _ccdf(data[f"{direction}_degree"]["frequency"])
                    axis.step(x, y, where="post", color=color, linestyle=linestyle, lw=1.4,
                              marker="." if len(x) == 1 else None, label=f"{direction.title()}-degree")
                if not data["active_accounts"]:
                    axis.text(.5, .5, "No retained events", transform=axis.transAxes, ha="center", va="center")
            axes[0].legend(loc="lower right", bbox_to_anchor=(1, 1.04), frameon=False, ncols=2)
            axes[-1].set_xlabel("Event degree")
            stem = f"network_degree_{result['topic']}"
            paths = [destination / f"{stem}.{extension}" for extension in ("png", "pdf")]
            for path in paths:
                save_figure(figure, path, dpi=220)
            return paths
        finally:
            plt.close(figure)


def run_network_description(topic, *, project=PROJECT_ROOT):
    if topic not in TOPICS:
        raise ValueError("Unknown topic.")
    paths = load_paths(project)
    interactions, users, k, manifest_digest, reuse_key = require_retained_interfaces(
        paths, topic, project=project, pre_label=True)
    if k != 3 or not isinstance(reuse_key, str) or not re.fullmatch(r"[0-9a-f]{64}", reuse_key):
        raise ValueError("Expected the Pass 2 evidence threshold and Pass 1 reuse digest.")

    user_columns = ("user", "evidence_posts")
    interaction_columns = ("actor", "target_author", "layer")
    with ParquetFile(users) as user_file, ParquetFile(interactions) as event_file:
        _check_schema(user_file, USERS, user_columns)
        _check_schema(event_file, INTERACTIONS, interaction_columns)
        evidence = {row["user"] for batch in user_file.iter_batches(columns=user_columns)
                    for row in batch.to_pylist() if row["evidence_posts"] >= k}
        eligible = {layer: [] for layer in LAYERS}
        for batch in event_file.iter_batches(columns=interaction_columns):
            for row in batch.to_pylist():
                actor, target, layer = row["actor"], row["target_author"], row["layer"]
                if layer not in eligible or actor is None or target is None:
                    raise ValueError("Expected a directed action in a retained interaction layer.")
                if actor != target and actor in evidence and target in evidence:
                    eligible[layer].append(Interaction(actor, target, layer, None))

    common = cohort_variants(eligible)["common"]
    layers, overlap = _summarize(induce(eligible, common))
    result = {
        "topic": topic,
        "primary_k": k,
        "common_cohort_accounts": len(common[LAYERS[0]]),
        "layers": layers,
        "pooled_cross_layer_pair_share": overlap,
        "generation": generation_record(project, f"python -m wtad network-description --topic {topic}",
                                        config_names=("pass2.toml",), pass1_reuse_key=reuse_key,
                                        pass2_manifest_sha256=manifest_digest),
    }
    results, figures = project / "results", project / "figures"
    with run_lock(results), TemporaryDirectory(dir=results) as directory:
        staging = Path(directory)
        result_path = staging / f"network_description_{topic}.json"
        write_json(result_path, result)
        figure_paths = _draw(result, staging)
        figures.mkdir(exist_ok=True)
        for path in figure_paths:
            path.replace(figures / path.name)
        result_path.replace(results / result_path.name)
