"""Evaluate a completed private Pass 2 dictionary audit."""

from collections import Counter
import csv

from .config import PROJECT_ROOT, load_paths
from .pass1_state import read_json, write_json
from .pass2_sheets import STRATA, inclusion_probability
from .private_paths import coding_paths
from .rq2_stats import count_interval


def evaluate_topic(coding, topic):
    derived = coding.derived
    returns = derived / "coding_returns"
    if returns.resolve().is_relative_to(PROJECT_ROOT):
        raise ValueError("Topicality returns require private storage outside the repository")
    sheet = returns / f"topicality_{topic}.completed.csv"
    key = returns / f"topicality_{topic}_key.csv"
    sample = read_json(returns / "pass2_manifest.json")["coding_sheets"][topic]
    with sheet.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    with key.open(encoding="utf-8-sig", newline="") as stream:
        keys = list(csv.DictReader(stream))
    labels = {row["display_id"]: row["topical_yes_no"].strip().lower() for row in rows}
    if (len(labels) != len(rows) or len(rows) != len(keys) or len(rows) != sample["total_draws"]
            or labels.keys() != {row["display_id"] for row in keys} or not set(labels.values()) <= {"yes", "no"}):
        raise ValueError("Complete exactly one yes/no topicality judgment per original display row")
    populations = sample["population_by_stratum"]
    enriched = sample["enriched_draws"]
    sizes, hits, weighted = Counter(), Counter(), Counter()
    for row in keys:
        stratum = row["stratum"]
        pi = inclusion_probability(populations[stratum], enriched.get(stratum, 0),
                                   sum(populations.values()), sum(enriched.values()), sample["random_draws"])
        if float(row["inclusion_probability"]) != pi:
            raise ValueError("The topicality key disagrees with the Pass 2 sampling probabilities")
        sizes[stratum] += 1
        if labels[row["display_id"]] == "yes":
            hits[stratum] += 1
            weighted[stratum] += 1 / pi
    # Conditional on the realised stratum sizes, the combined draw is uniform within each stratum.
    bounds = {name: count_interval(populations[name], sizes[name], hits[name], .05 / len(STRATA))
              for name in STRATA}
    output = {}
    for name, inside in (("strict", STRATA[:1]), ("broad", STRATA[:2])):
        outside = set(STRATA) - set(inside)
        frame_hits = sum(populations[part] for part in inside)
        denom = sum(sizes[part] / float(inclusion_probability(
            populations[part], enriched.get(part, 0), sum(populations.values()), sum(enriched.values()),
            sample["random_draws"])) for part in inside if sizes[part])
        true_hits = sum(weighted[part] for part in inside)
        total = sum(weighted.values())
        lo, hi = [sum(bounds[part][i] for part in inside) for i in (0, 1)]
        miss_lo, miss_hi = [sum(bounds[part][i] for part in outside) for i in (0, 1)]
        output[name] = {
            "precision": true_hits / denom if denom else None,
            "precision_ci95": [lo / frame_hits, hi / frame_hits] if frame_hits else None,
            "recall": true_hits / total if total else None,
            "recall_ci95": [lo / (lo + miss_hi) if lo + miss_hi else 0,
                            hi / (hi + miss_lo) if hi + miss_lo else 1] if total else None,
            "estimated_true_hits": true_hits, "weighted_dictionary_hits": denom,
            "dictionary_hits_in_frame": frame_hits,
            "estimated_topical_posts_in_frame": total,
        }
    path = returns / f"topicality_{topic}_evaluation.json"
    write_json(path, {"topic": topic, "rows": len(rows), "dictionary": output})
    print(path)


def run_cli(topic):
    source = load_paths()
    evaluate_topic(coding_paths(source), topic)
