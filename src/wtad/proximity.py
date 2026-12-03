"""Score retained directed pairs and report follow coverage before labelling."""

from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .analysis_inputs import parquet_rows, require_retained_interfaces
from .follow_index import FollowIndex, private_directory
from .pass1_state import file_sha256, read_json, run_lock, write_json
from .results_manifest import generation_record, publish_result
from .rq1 import Interaction, LAYERS, cohort_variants, induce, post_reactions

VERSION = 2
PRIMARY = "overlap_median"
MIN_BIN_PAIRS = 100
STATUS = ("missing_both_lists", "missing_one_list", "empty_after_direct_edge_exclusion", "scorable")
STRATA = {
    PRIMARY: ("far", "near"),
    "overlap_tercile": ("low", "middle", "high"),
    "adamic_adar_median": ("far", "near"),
    "trimmed_overlap_median": ("far", "near"),
    "jaccard_matched_median": ("far", "near"),
}


def _contains(sorted_values, value):
    pos = sorted_values.searchsorted(value)
    return pos < len(sorted_values) and sorted_values[pos] == value


def score_pairs(index, pairs):
    pairs = sorted(set(pairs))
    users = np.array(sorted({node for pair in pairs for node in pair}), dtype=np.int64)
    positions = index.users.searchsorted(users)
    user_positions = {int(user): int(pos) for user, pos in zip(users, positions, strict=True)
                      if pos < len(index.users) and index.users[pos] == user}
    top_targets = index.targets[index.top]
    cache = {}
    for actor, target in pairs:
        pair = (min(actor, target), max(actor, target))
        if pair not in cache:
            cache[pair] = _score(index, user_positions, top_targets, *pair)
        result = cache[pair].copy()
        left, right = result.pop("left_degree", None), result.pop("right_degree", None)
        if actor > target:
            left, right = right, left
            result["actor_trimmed_followees"], result["target_trimmed_followees"] = (
                result["target_trimmed_followees"], result["actor_trimmed_followees"])
        yield {"actor": actor, "target_author": target, "actor_followees": left,
               "target_followees": right, **result}


def _score(index, positions, top, first, second):
    result = dict.fromkeys(("common_followees", "adamic_adar", "trimmed_common_followees", "jaccard",
                            "actor_trimmed_followees", "target_trimmed_followees"))
    a, b = positions.get(first), positions.get(second)
    if a is None or b is None:
        return result | {"status": STATUS[0 if a is None and b is None else 1]}
    left, right = index.outgoing(a), index.outgoing(b)
    ab, ba = int(_contains(left, second)), int(_contains(right, first))
    ka, kb = len(left) - ab, len(right) - ba
    result.update(left_degree=ka, right_degree=kb)
    if not ka or not kb:
        return result | {"status": STATUS[2]}
    # Index lists have no self edges. Neither focal user can be in the intersection.
    common = np.intersect1d(left, right, assume_unique=True)
    count = len(common)
    columns = index.targets.searchsorted(common)
    degrees = index.in_degrees[columns]  # Every common followee has at least two followers.
    ta = int(index.trimmed_degrees[a]) - ab * (not _contains(top, second))
    tb = int(index.trimmed_degrees[b]) - ba * (not _contains(top, first))
    trimmed = int(np.count_nonzero(~index.top[columns]))
    return result | {
        "status": STATUS[3], "common_followees": count,
        "adamic_adar": float(np.sum(1 / np.log(degrees))), "jaccard": count / (ka + kb - count),
        "trimmed_common_followees": trimmed if ta and tb else None,
        "actor_trimmed_followees": ta, "target_trimmed_followees": tb,
    }


def _size_bins(rows, degrees):
    """Assign pairs to the narrowest reference bin with enough observations."""
    fine = defaultdict(list)
    for row in rows:
        x, y = sorted(row[field] for field in degrees)
        fine[x.bit_length() - 1, y.bit_length() - 1].append(row)
    remaining = list(fine)
    width = 1
    while remaining and len(rows) >= MIN_BIN_PAIRS:
        parent = defaultdict(list)
        for (x, y), group in fine.items():
            parent[x // width, y // width].extend(group)
        sparse = []
        for key, children in _group_children(remaining, width).items():
            reference = parent[key]
            if len(reference) >= MIN_BIN_PAIRS:
                assigned = [row for child in children for row in fine[child]]
                yield f"{width}:{key[0]}:{key[1]}", assigned, reference
            else:
                sparse.extend(children)
        remaining = sparse
        width *= 2


def _group_children(children, width):
    groups = defaultdict(list)
    for x, y in children:
        groups[x // width, y // width].append((x, y))
    return groups


def assign_strata(scores):
    """Calibrate on one observation per ordered pair across the retained layers."""
    thresholds = {}
    for field, metric, quantiles, degrees in (
        (PRIMARY, "common_followees", (.5,), ("actor_followees", "target_followees")),
        ("overlap_tercile", "common_followees", (1 / 3, 2 / 3), ("actor_followees", "target_followees")),
        ("adamic_adar_median", "adamic_adar", (.5,), ("actor_followees", "target_followees")),
        ("trimmed_overlap_median", "trimmed_common_followees", (.5,),
         ("actor_trimmed_followees", "target_trimmed_followees")),
        ("jaccard_matched_median", "jaccard", (.5,), ("actor_followees", "target_followees")),
    ):
        scorable = [row for row in scores if row[metric] is not None]
        for row in scores:
            row[field] = None
        thresholds[field] = {}
        for group, rows, reference in _size_bins(scorable, degrees):
            values = [row[metric] for row in rows]
            distribution = np.sort([row[metric] for row in reference])
            cuts = np.quantile(distribution, quantiles)
            bins = cuts.searchsorted(values, side="left")
            for row, code in zip(rows, bins, strict=True):
                row[field] = STRATA[field][code]
            if field == PRIMARY:
                percentiles = (distribution.searchsorted(values, "left") + distribution.searchsorted(values, "right"))
                for row, rank in zip(rows, percentiles, strict=True):
                    row["overlap_percentile"] = float(rank) / (2 * len(distribution))
            thresholds[field][group] = {"cuts": cuts.tolist(), "reference_pairs": len(distribution),
                                        "assigned_pairs": len(rows), "ties": [values.count(cut) for cut in cuts]}
    return thresholds


def _feasibility(by_layer, scores):
    lookup = {(row["actor"], row["target_author"]): row for row in scores}
    pairs = {layer: {(edge.actor, edge.target) for edge in edges} for layer, edges in by_layer.items()}
    pair_summary = {}
    for name, population in [("pooled", set().union(*pairs.values())), *pairs.items()]:
        rows = [lookup[pair] for pair in population]
        status = Counter(row["status"] for row in rows)
        pair_summary[name] = {"pairs": len(rows), "coverage": {key: status[key] for key in STATUS}}
        for field, strata in STRATA.items():
            counts = Counter(row[field] for row in rows)
            pair_summary[name][field] = {key: counts[key] for key in strata} | {"unscored": counts[None]}

    authors, actors = post_reactions(by_layer)
    support = {}
    for layers in (("reply", "repost"), LAYERS):
        counts = Counter()
        target_authors = defaultdict(set)
        for post, reactions in actors.items():
            if any(layer not in reactions for layer in layers):
                continue
            cells = [Counter(lookup[actor, authors[post]][PRIMARY] for actor in reactions[layer])
                     for layer in layers]
            conditions = {
                "matched": True,
                "matched_scorable": all(cell["far"] + cell["near"] for cell in cells),
                "both_strata_at_least_one": all(min(cell["far"], cell["near"]) >= 1 for cell in cells),
                "both_strata_at_least_two": all(min(cell["far"], cell["near"]) >= 2 for cell in cells),
            }
            for name, met in conditions.items():
                if met:
                    counts[name] += 1
                    target_authors[name].add(authors[post])
        support["+".join(layers)] = {name: {"posts": counts[name], "authors": len(target_authors[name])}
                                    for name in ("matched", "matched_scorable", "both_strata_at_least_one",
                                                 "both_strata_at_least_two")}
    return {"pairs": pair_summary, "same_post": support}


def retained_edges(interactions):
    by_layer = {layer: [] for layer in LAYERS}
    for row in parquet_rows(interactions, ("actor", "target_author", "layer", "target_post_id")):
        actor, target, layer = row["actor"], row["target_author"], row["layer"]
        if actor != target:
            by_layer[layer].append(Interaction(actor, target, layer, row["target_post_id"]))
    return by_layer


def run_proximity(paths, topic, project):
    interactions, users, minimum, pass2_digest, reuse_key = require_retained_interfaces(paths, topic, project=project)
    private = private_directory(paths, project)
    index = FollowIndex(private / "index")
    index_digest = file_sha256(private / "index/manifest.json")
    by_layer = retained_edges(interactions)
    pairs = {(edge.actor, edge.target) for edges in by_layer.values() for edge in edges}
    scores = list(score_pairs(index, pairs))
    thresholds = assign_strata(scores)
    field_types = {
        **dict.fromkeys(("actor", "target_author", "actor_followees", "target_followees",
                         "common_followees", "trimmed_common_followees", "actor_trimmed_followees",
                         "target_trimmed_followees"), pa.int64()),
        **dict.fromkeys(("adamic_adar", "jaccard", "overlap_percentile"), pa.float64()),
        **dict.fromkeys(("status", *STRATA), pa.string()),
    }
    table = pa.Table.from_pylist(scores, schema=pa.schema(list(field_types.items())))
    evidence = {r["user"] for r in parquet_rows(users, ("user", "evidence_posts")) if r["evidence_posts"] >= minimum}
    evidence_edges = {layer: [edge for edge in edges if edge.actor in evidence and edge.target in evidence]
                      for layer, edges in by_layer.items()}
    common = cohort_variants(evidence_edges)["common"]
    broad = cohort_variants(by_layer)["common"]
    aggregate = {
        "version": VERSION, "topic": topic, "index_manifest_sha256": index_digest,
        "follow_index_edges": index.receipt["full"]["edges"],
        "all_retained": _feasibility(by_layer, scores),
        "retained_common_cohort": {"accounts": len(broad[LAYERS[0]]), **_feasibility(induce(by_layer, broad), scores)},
        "evidence_eligible_common_cohort": {"accounts": len(common[LAYERS[0]]),
                                            **_feasibility(induce(evidence_edges, common), scores)},
    }
    report = aggregate | {"pass2_manifest_sha256": pass2_digest, "thresholds": thresholds,
                          "minimum_bin_pairs": MIN_BIN_PAIRS}
    destination = private / topic
    with run_lock(destination), TemporaryDirectory(dir=destination) as scratch:
        staged = Path(scratch) / "pairs.parquet"
        pq.write_table(table, staged, compression="zstd")
        report["pairs_sha256"] = file_sha256(staged)
        staged.replace(destination / staged.name)
        write_json(destination / "feasibility.json", report)
        generation = generation_record(project, f"python -m wtad proximity --topic {topic}",
                                       config_names=("pass2.toml",), pass1_reuse_key=reuse_key,
                                       pass2_manifest_sha256=pass2_digest, index_manifest_sha256=index_digest)
        publish_result(project, f"proximity_feasibility_{topic}.json",
                       aggregate | {"primary_k": minimum, "generation": generation})
    return report


def refresh_proximity_aggregate(paths, topic, project):
    """Add the count to an existing aggregate bound to this immutable index."""
    from hashlib import sha256
    import json

    index_manifest = (private_directory(paths, project) / "index/manifest.json").read_bytes()
    digest = sha256(index_manifest).hexdigest()
    filename = f"proximity_feasibility_{topic}.json"
    aggregate = read_json(project / "results" / filename)
    if (aggregate["topic"] != topic or aggregate["version"] != VERSION
            or aggregate["index_manifest_sha256"] != digest):
        raise ValueError("Proximity aggregate differs from the current follow index. Rebuild proximity.")
    edges = json.loads(index_manifest)["full"]["edges"]
    generation = aggregate["generation"]
    command = f"python -m wtad proximity --topic {topic} --aggregate-only"
    publish_result(project, filename, aggregate | {
        "follow_index_edges": edges,
        "generation": generation | {"generating_command": command,
                                    "base_generating_command": generation.get("base_generating_command",
                                                                              generation["generating_command"])},
    })
    return {"topic": topic, "follow_index_edges": edges}


def require_proximity(paths, topic, project, pass2_digest):
    private = private_directory(paths, project)
    path = private / topic / "pairs.parquet"
    if not path.is_file():
        raise RuntimeError(f"Run python -m wtad proximity --topic {topic} before follow-network outcomes.")
    receipt = read_json(path.with_name("feasibility.json"))
    if (receipt["version"] != VERSION or receipt["topic"] != topic
            or receipt["index_manifest_sha256"] != file_sha256(private / "index/manifest.json")
            or receipt["pass2_manifest_sha256"] != pass2_digest or receipt["pairs_sha256"] != file_sha256(path)):
        raise ValueError("Follow proximity differs from the current inputs. Rebuild proximity.")
    return path, receipt


def pair_strata(path, fields=tuple(STRATA)):
    return {(row["actor"], row["target_author"]): tuple(row[field] for field in fields)
            for row in parquet_rows(path, ("actor", "target_author", *fields))}
