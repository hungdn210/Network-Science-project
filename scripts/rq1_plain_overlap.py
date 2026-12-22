"""Compare the published same-post RQ1 score with plain follow overlap."""

import argparse
from math import log1p
from pathlib import Path
import sys
from typing import NamedTuple

import numpy as np

from wtad.config import PROJECT_ROOT, load_paths
from wtad.follow_index import FollowIndex, private_directory
from wtad.follow_only import DRAWS, ROLES, SEED, _estimate, _load_inputs, _matched_posts, _scored_posts
from wtad.pass1_state import write_json
from wtad.proximity import _contains
from wtad.rq1 import CONTRASTS, cohort_variants, contrast_name, induce


# Preserve the precision supplied for each headline estimate.
PUBLISHED = {
    "israel_palestine": ((11_984, "-0.823"), (7_013, "-1.80"), (4_850, "2.147")),
    "russia_ukraine": ((4_793, "-1.938"), (2_568, "-2.391"), (1_480, "1.286")),
}
STREAMS = ("primary", "secondary.quote_minus_repost", "secondary.reply_minus_quote")
NOTES = [
    "The headline sample is the retained common cohort. Percentiles use the reference of all retained pairs.",
    "Full lists come from the follow index, which deduplicates edges and removes self-follows. Each focal "
    "account is removed from the other account's list. This is also the primary score's followee set. "
    "Top-1% trimming applies only to a separate robustness score, so Jaccard is computed once.",
    "An empty union is assigned zero Jaccard. Empty unions are counted once per directed pair within each scope.",
    "Layer length summaries give equal weight to each distinct reactor within a post and layer. Counts use "
    "the same focal-account exclusion as Jaccard. Contrasts give each matched post equal weight.",
    "OLS uses one row per scored directed pair across all retained layers, an intercept, log1p of each "
    "followee count, and their product. Residual contrasts are exploratory. The OLS fit is fixed in the bootstrap.",
    "Each outcome uses the headline contrast's author-block bootstrap stream and a 95% percentile interval.",
]


class ReproductionError(RuntimeError):
    """An aggregate differs from the supplied published result."""


class PairMetrics(NamedTuple):
    jaccard: float
    log_reactor: float
    log_author: float


def _overlap(reactor_list, author_list, reactor, author):
    """Return Jaccard as a proportion, adjusted list lengths, and an empty-union flag."""
    reactor_degree = len(reactor_list) - int(_contains(reactor_list, author))
    author_degree = len(author_list) - int(_contains(author_list, reactor))
    # As in proximity._score, self-follows are absent, so neither focal account can be common.
    common = len(np.intersect1d(reactor_list, author_list, assume_unique=True))
    union = reactor_degree + author_degree - common
    return (common / union if union else 0.0), reactor_degree, author_degree, union == 0


def _pair_metrics(index, pairs):
    accounts = np.array(sorted({account for pair in pairs for account in pair}), dtype=np.int64)
    positions = index.users.searchsorted(accounts)
    if np.any(positions == len(index.users)) or np.any(index.users[positions] != accounts):
        raise ValueError("A scored pair has an endpoint missing from the follow index.")
    outgoing = {account: index.outgoing(position) for account, position in
                zip(accounts.tolist(), positions, strict=True)}
    metrics, empty_pairs = {}, set()
    for reactor, author in pairs:
        overlap, reactor_degree, author_degree, empty = _overlap(outgoing[reactor], outgoing[author], reactor, author)
        pair = (reactor, author)
        metrics[pair] = PairMetrics(overlap, log1p(reactor_degree), log1p(author_degree))
        if empty:
            empty_pairs.add(pair)
    return metrics, empty_pairs


def _residualize(metrics):
    jaccard, reactor, author = np.asarray(list(metrics.values()), dtype=float).T
    design = np.column_stack((np.ones(len(jaccard)), author, reactor, author * reactor))
    coefficients, _, rank, _ = np.linalg.lstsq(design, jaccard, rcond=None)
    residuals = dict(zip(metrics, (jaccard - design @ coefficients).tolist(), strict=True))
    model = {
        "fit_pairs": len(metrics),
        "rank": int(rank),
        "coefficients_pp": dict(zip(("intercept", "log_author", "log_reactor", "interaction"),
                                    (100 * coefficients).tolist(), strict=True)),
    }
    return residuals, model


def _contrast(stream, posts, authors, outcome, units, left, right):
    result = _estimate(stream, posts, authors, outcome, units, left, right)
    return {
        "estimate": result["estimate"],
        "units": result["units"],
        "posts": result["posts"],
        "authors": result["authors"],
        "layer_means": result["layer_means"],
        "interval95": result["author_bootstrap_pp"]["interval95"],
        "defined_bootstrap_draws": result["author_bootstrap_pp"]["defined_draws"],
        "bootstrap_stream_name": stream,
    }


def _layer_lengths(posts, layer, metrics):
    reactor, shorter = [], []
    for layers in posts.values():
        for pair in layers[layer]:
            value = metrics[pair]
            reactor.append(value.log_reactor)
            shorter.append(min(value.log_reactor, value.log_author))
    return {
        "reactor_observations": len(reactor),
        "mean_log_reactor_followees": float(np.mean(reactor)),
        "median_log_reactor_followees": float(np.median(reactor)),
        "mean_log_shorter_followee_list": float(np.mean(shorter)),
    }


def run_topic(topic, *, project=PROJECT_ROOT):
    paths = load_paths(project)
    _, edges, scores, _ = _load_inputs(paths, topic, project)
    authors, scored = _scored_posts(induce(edges, cohort_variants(edges)["common"]), scores)

    contrasts, matched = {}, {}
    for (left, right), suffix, (expected_posts, expected_score) in zip(
        CONTRASTS, STREAMS, PUBLISHED[topic], strict=True
    ):
        name = contrast_name(left, right)
        posts = _matched_posts(scored, (left, right))
        if len(posts) != expected_posts:
            raise ReproductionError(f"{topic} {name} post count differs from published support "
                                    f"({len(posts)} observed, {expected_posts} published).")
        stream = f"{topic}.{suffix}"
        score = _contrast(stream, posts, authors, lambda pair: scores[pair][1], "percentile points", left, right)
        precision = len(expected_score.partition(".")[2])
        observed = f"{score['estimate']:.{precision}f}"
        if observed != expected_score:
            raise ReproductionError(f"{topic} {name} score differs at published precision "
                                    f"({observed} observed, {expected_score} published).")
        matched[left, right] = posts
        contrasts[name] = {"published_score": float(expected_score), "score": score}

    index = FollowIndex(private_directory(paths, project) / "index")
    metrics, empty_pairs = _pair_metrics(index, scores)
    residuals, model = _residualize(metrics)
    for (left, right), posts in matched.items():
        row = contrasts[contrast_name(left, right)]
        stream = row["score"]["bootstrap_stream_name"]
        # The project's estimator multiplies inputs by 100 for reporting.
        row["reactor_log_followees"] = _contrast(stream, posts, authors, lambda pair: metrics[pair].log_reactor / 100,
                                                "log(1 + followees)", left, right)
        row["jaccard"] = _contrast(stream, posts, authors, lambda pair: metrics[pair].jaccard,
                                    "percentage points", left, right)
        row["length_adjusted_jaccard"] = _contrast(stream, posts, authors, residuals.__getitem__,
                                                    "percentage points", left, right)
        row["length_by_layer"] = {layer: _layer_lengths(posts, layer, metrics) for layer in (left, right)}
        row["empty_union_pairs"] = 0
        if empty_pairs:
            row["empty_union_pairs"] = len({pair for layers in posts.values() for layer in (left, right)
                                            for pair in layers[layer] if pair in empty_pairs})
    return {"contrasts": contrasts, "empty_union_scored_pairs": len(empty_pairs), "length_adjustment": model}


def _display(result):
    interval = result["interval95"]
    bounds = f"[{interval[0]:+.3f}, {interval[1]:+.3f}]" if interval is not None else "[unavailable]"
    return f"{result['estimate']:+.3f} {bounds}"


def _print_table(by_topic):
    columns = {"score": "Score (percentile pts)", "jaccard": "Jaccard (pp)",
               "reactor_log_followees": "Log followee gap", "length_adjusted_jaccard": "Adjusted Jaccard (pp)"}
    for topic, result in by_topic.items():
        print(f"\n{topic} | estimates and 95% intervals")
        print(f"{'Contrast':<22} {'Posts':>6} {'Authors':>7} " + " ".join(f"{label:<25}" for label in columns.values()))
        for name, row in result["contrasts"].items():
            label = name.replace("_minus_", " - ")
            score = row["score"]
            print(f"{label:<22} {score['posts']:>6} {score['authors']:>7} "
                  + " ".join(f"{_display(row[key]):<25}" for key in columns))


def main(argv=None, *, project=PROJECT_ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", required=True, choices=(*ROLES, "all"))
    parser.add_argument("--output", required=True, type=Path, help="Path for the aggregate JSON file")
    args = parser.parse_args(argv)
    topics = ROLES if args.topic == "all" else (args.topic,)
    by_topic = {}
    for topic in topics:
        try:
            by_topic[topic] = run_topic(topic, project=project)
        except ReproductionError as error:
            print(error, file=sys.stderr)
            return 1
        except Exception as error:
            # Input errors can contain private values or paths.
            print(f"T53 could not load or analyze the inputs for {topic} ({type(error).__name__}).", file=sys.stderr)
            return 1
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.output, {"bootstrap_seed": SEED, "bootstrap_draws": DRAWS, "topics": by_topic, "notes": NOTES})
    except OSError:
        print("T53 could not write the aggregate JSON file.", file=sys.stderr)
        return 1
    _print_table(by_topic)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
