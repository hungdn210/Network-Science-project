"""Time the production estimators on private topology and independent random labels."""

from itertools import chain
import math
from time import perf_counter

import numpy as np

from .analysis_inputs import parquet_rows, require_retained_interfaces
from .config import PROJECT_ROOT, load_paths, load_project
from . import null_reporting
from .null_config import load_nulls
from .pass1_state import peak_rss_bytes, write_json
from .pass2_text import TOPICS
from .rq1 import LAYERS, cohort_variants, directed_mixing, distinct_pairs, induce, prepare_inputs
from .rq1_synthetic import SEED, estimate_pair_inference, estimate_same_post
from . import rq3


NUMBER = (int, float)
OPTIONAL_NUMBER = (*NUMBER, type(None))
TRIAL_SCHEMA = {"draws_per_chain": (int,), "acceptance": [OPTIONAL_NUMBER],
                "iact_draws": OPTIONAL_NUMBER, "ess": NUMBER, "r_hat": OPTIONAL_NUMBER}
STAGES = ("load_interfaces", "random_labels_and_cohorts", "pair_null", "event_null",
          "same_post_ladder", "dyadic_inference", "rq3_folds")
SIZE_SCHEMA = {"events": (int,), "pairs": (int,), "active_accounts": (int,)}
SCHEMA = {
    "runtime_seconds": dict.fromkeys(STAGES, NUMBER),
    "peak_memory_bytes": (int,),
    "graph_sizes": {
        "proxy_labellable_accounts": (int,), "common_cohort_accounts": (int,),
        "common_layers": dict.fromkeys(LAYERS, SIZE_SCHEMA),
        "folds": dict.fromkeys(("1", "2"), SIZE_SCHEMA),
    },
    "mcmc_diagnostics": {unit: dict.fromkeys(LAYERS, [TRIAL_SCHEMA]) for unit in ("pair", "event")},
    "projected_real_runtime_seconds": {"same_retry_schedule": NUMBER, "maximum_retry_schedule": NUMBER},
}


def _valid(value, schema):
    if isinstance(schema, dict):
        return (type(value) is dict and value.keys() == schema.keys()
                and all(_valid(value[key], item) for key, item in schema.items()))
    if isinstance(schema, list):
        return type(value) is list and all(_valid(item, schema[0]) for item in value)
    return type(value) in schema and (value is None or 0 <= value and math.isfinite(value))


def write_dry_run(path, report):
    if not _valid(report, SCHEMA):
        raise ValueError("Dry-run payload violates the allowed output schema")
    path.parent.mkdir(exist_ok=True)
    write_json(path, report)


def random_stance(users, seed, k):
    ids = sorted(row["user"] for row in users if row["evidence_posts"] >= k)
    return [{"user": user, "side": str(side)} for user, side in
            zip(ids, np.random.default_rng(seed).choice(("A", "B"), len(ids)), strict=True)]


def _sizes(edges):
    return {"events": len(edges), "pairs": len({(e.actor, e.target, e.layer) for e in edges}),
            "active_accounts": len({node for e in edges for node in (e.actor, e.target)})}


def _trial_diagnostics(trial):
    acceptance = [sum(row["accepted"]) / sum(row["proposed"]) if sum(row["proposed"]) else None
                  for row in trial["chain_moves"]]
    return {"draws_per_chain": trial["draws_per_chain"], "acceptance": acceptance,
            "iact_draws": trial["iact_draws"], "ess": trial["ess"], "r_hat": trial["rhat"]}


def _maximum_retry_seconds(seconds, trials, start, warmup, thin):
    if not trials:
        return seconds
    cap = null_reporting.MAX_DRAWS_PER_CHAIN
    work = 0
    draws = start
    while True:
        work += warmup + thin * draws
        if draws >= cap:
            break
        draws = min(cap, draws * 2)
    observed_work = sum(warmup + thin * trial["draws_per_chain"] for trial in trials)
    return max(seconds, seconds * work / observed_work)


def run_dry_run(topic, seed, *, project=PROJECT_ROOT):
    if topic not in TOPICS or seed < 0:
        raise ValueError("Invalid dry-run topic or seed")
    timings = {}

    def stage(name, function, *args):
        started = perf_counter()
        result = function(*args)
        timings[name] = perf_counter() - started
        return result

    def load():
        interactions, users, k, _, _ = require_retained_interfaces(load_paths(project), topic, project=project)
        if k != 3:
            raise ValueError("The blinded workload requires k = 3")
        return (list(parquet_rows(interactions, ("actor", "target_author", "layer", "target_post_id"))),
                list(parquet_rows(users, ("user", "evidence_posts"))), k)

    def prepare(rows, users, k):
        stance = random_stance(users, seed, k)
        eligible, labels, _ = prepare_inputs(rows, stance)
        cohorts = cohort_variants(eligible)
        common = {user: labels[user] for user in sorted(cohorts["common"][LAYERS[0]])}
        if not common:
            raise ValueError("The proxy common cohort is empty")
        return labels, common, induce(eligible, cohorts["common"]), induce(eligible, cohorts["union"])

    rows, users, k = stage("load_interfaces", load)
    all_labels, labels, common, union = stage("random_labels_and_cohorts", prepare, rows, users, k)
    del rows, users
    rng = np.random.default_rng(SEED)
    settings = load_nulls(project)
    diagnostics = {}
    maximum_null_seconds = 0.0
    for unit, warmup, thin in (("pair", settings.pair.warmup_sweeps, settings.pair.thin_sweeps),
                               ("event", settings.event.switch_warmup_sweeps, settings.event.switch_thin_sweeps)):
        by_layer = {}
        started = perf_counter()
        for layer in LAYERS:
            before = perf_counter()
            report = null_reporting.production_reference(layer, common[layer], labels, settings, unit)
            trials = [_trial_diagnostics(trial) for trial in report["trials"]]
            by_layer[layer] = trials
            maximum_null_seconds += _maximum_retry_seconds(
                perf_counter() - before, trials, getattr(settings, unit).samples_per_chain, warmup, thin)
        timings[f"{unit}_null"] = perf_counter() - started
        diagnostics[unit] = by_layer

    # Union estimates need all proxy-labelled endpoints used by the union population.
    def ladders():
        for edges in (common, union):
            estimate_same_post(edges, all_labels, 999, rng)

    def dyadic():
        raw = {layer: directed_mixing(distinct_pairs(common[layer]), labels)["cross_share"] for layer in LAYERS}
        sesoi = load_project(project)["inference"]["sesoi_percentage_points"]
        estimate_pair_inference(common, labels, raw, sesoi, 999, rng)

    def bridge():
        folds = rq3.split_folds(chain.from_iterable(common.values()), rq3.SEED)
        rq3.analyze_folds(folds, labels)
        return {str(fold.number): _sizes(fold.events) for fold in folds}

    stage("same_post_ladder", ladders)
    stage("dyadic_inference", dyadic)
    fold_sizes = stage("rq3_folds", bridge)
    elapsed = sum(timings.values())
    report = {
        "runtime_seconds": timings,
        "peak_memory_bytes": peak_rss_bytes(),
        "graph_sizes": {"proxy_labellable_accounts": len(all_labels), "common_cohort_accounts": len(labels),
                        "common_layers": {layer: _sizes(common[layer]) for layer in LAYERS}, "folds": fold_sizes},
        "mcmc_diagnostics": diagnostics,
        "projected_real_runtime_seconds": {
            "same_retry_schedule": elapsed,
            "maximum_retry_schedule": max(elapsed, elapsed - timings["pair_null"] - timings["event_null"]
                                          + maximum_null_seconds),
        },
    }
    return write_dry_run(project / "results" / f"dry_run_{topic}.json", report)
