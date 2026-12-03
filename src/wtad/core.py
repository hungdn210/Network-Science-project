"""Rebuild the frozen primary analysis required by G3."""

from hashlib import sha256
import numpy as np

from .analysis_freeze import follow_only_topic, has_frozen_marker, require_topic_decision
from .analysis_inputs import ANALYSIS_CONFIGS, require_analysis_inputs, require_retained_interfaces
from .config import PROJECT_ROOT, load_paths, load_project
from .pass1_state import write_json
from .private_paths import coding_paths
from .results_manifest import generation_record
from .rq1 import cohort_variants, induce, prepare_inputs
from .rq1_synthetic import SEED, estimate_rq1


def run_core(topic=None, stance=None, *, project=PROJECT_ROOT, command="python -m wtad core", require_g2=False,
             include_nulls=False, include_sensitivities=True, coverage_exclusions=None, include_follow=True):
    use_follow = require_g2 and include_follow
    if use_follow:
        plan = project / "analysis_plan.md"
        plan_bytes = plan.read_bytes() if plan.is_file() else b""
        plan_text = plan_bytes.decode("utf-8-sig")
        if has_frozen_marker(plan_text) and (fallback := follow_only_topic(plan_text, topic)):
            if stance is not None or coverage_exclusions is not None:
                raise ValueError("The follow-only branch uses the retained interactions and follow index.")
            _run_follow_only(fallback, project, command, sha256(plan_bytes).hexdigest())
            return
    source = require_analysis_inputs(topic, stance, project=project, require_g2=require_g2)
    if use_follow:
        from .proximity import PRIMARY, pair_strata, require_proximity

        proximity_path, proximity_receipt = require_proximity(load_paths(project), source.topic, project,
                                                             source.provenance["pass2_manifest_sha256"])
    stance_rows = source.stance_rows()
    rows = source.interaction_rows()
    if use_follow:
        # RQ2 uses observed retained endpoints, including for cutoff calibration.
        from .rq2_decomposition import decompose

        retained, rq2_labels, _ = prepare_inputs(rows, stance_rows)
        cohorts = cohort_variants(retained)
        rq2_estimates = decompose(induce(retained, cohorts["common"]), rq2_labels,
                                  pair_strata(proximity_path), bootstrap_rng=np.random.default_rng(SEED))
        del retained, cohorts, rq2_labels
        rows = source.interaction_rows()
    if include_sensitivities:
        from .sensitivity_inputs import retained_rows

        rows = list(retained_rows(source))
    eligible, labels, attrition = prepare_inputs(rows, stance_rows)
    sesoi = load_project(project)["inference"]["sesoi_percentage_points"]
    verification = None
    if require_g2:
        from .stance_model import METHOD
        from .stance_verification import run_verification

        coding = coding_paths(load_paths(project), project)
        keys = coding.derived / "stance_keys"
        canonical = keys / "model" / source.topic / f"stance_{source.topic}_{METHOD}.parquet"
        heldout_snapshot = keys / "heldout" / source.topic / "pre_adjudication.csv"
        if source.stance.resolve() == canonical.resolve() and heldout_snapshot.is_file():
            verification = run_verification(source.topic, project=project)
    adequate = verification is not None and verification["passes_final_measurement"]
    verdict = "final_measurement_pending"
    if adequate:
        verdict = "final_measurement_passed"
    elif verification is not None and not verification["pending_batch"]:
        verdict = "final_measurement_unresolved"
    estimates = estimate_rq1(eligible, labels, attrition, sesoi, np.random.default_rng(SEED),
                             measurement_adequate=adequate)
    result = {
        "synthetic": False, "topic": source.topic, "seed": SEED,
        "measurement_verdict": verdict,
        "minority_verification": verification,
        "label_error_common_cohort": {"status": "requires held-out label-error counts"},
        "generation": generation_record(project, command, config_names=ANALYSIS_CONFIGS, **source.provenance),
        **estimates,
    }
    if include_nulls:
        from .null_reporting import production_references

        result["null_references"] = production_references(eligible, labels, project)
        result["generation"] = generation_record(project, command, config_names=(*ANALYSIS_CONFIGS, "nulls.toml"),
                                                 **source.provenance)
    output = project / "results" / (f"rq1_{source.topic}.json" if require_g2 else "rq1.json")
    output.parent.mkdir(exist_ok=True)
    if include_sensitivities:
        from .sensitivity import SCHEMA_VERSION, estimate_sensitivities
        from .sensitivity_inputs import load_sensitivity_inputs

        inputs = load_sensitivity_inputs(source, rows, project, coverage_exclusions)
        variants = estimate_sensitivities(inputs, stance_rows, eligible, labels, result, sesoi)
        result["label_error_common_cohort"] = variants["label_error"]["estimates"] or {
            "status": variants["label_error"]["reason"]}
        configs = (*ANALYSIS_CONFIGS, "nulls.toml", "pass1.toml", "superset_terms.toml")
        generation = generation_record(project, command, config_names=configs,
                                       **source.provenance, **inputs.input_hashes)
        write_json(output.with_name(f"sensitivity_{source.topic}.json"), {
            "schema_version": SCHEMA_VERSION, "topic": source.topic, "generation": generation, "variants": variants,
        })
        print(f"results/sensitivity_{source.topic}.json")
    write_json(output, result)
    if require_g2 and source.topic == require_topic_decision(
            (project / "analysis_plan.md").read_text(encoding="utf-8-sig")):
        write_json(output.with_name("rq1.json"), result)
    if use_follow:
        name = f"rq2_decomposition_{source.topic}.json"
        write_json(output.with_name(name), {
            "synthetic": False, "topic": source.topic, "branch": "stance_primary",
            "generation": generation_record(project, command, config_names=ANALYSIS_CONFIGS,
                                            **source.provenance, proximity_sha256=proximity_receipt["pairs_sha256"]),
            "cohort": "common", "effect_units": "proportion", "primary": PRIMARY,
            "headline_estimand": "same_post_ladder.estimates.equal_weight_within_post",
            "variants": rq2_estimates,
        })
        print(f"results/{name}")
        ladder = rq2_estimates[PRIMARY]["same_post_ladder"]
        headline = ladder["estimates"]["equal_weight_within_post"]["delta"]
        if headline is not None:
            print(f"RQ1 same-post reply-minus-repost: {100 * headline:.4f} pp ({ladder['matched_posts']} scored posts)")
    primary = result["pooled_pair_lpm"]["contrasts"]["reply_minus_repost"]
    print(f"results/{output.name} ({source.topic})")
    if primary["ci95_pp"] is None:
        raise RuntimeError("RQ1 reply-minus-repost dyadic 95% interval is undefined. G3 rebuild is incomplete.")
    lower, upper = primary["ci95_pp"]
    print(f"RQ1 pooled reply-minus-repost: {primary['effect_pp']:.4f} pp (dyadic 95% CI {lower:.4f}, {upper:.4f})")


def _run_follow_only(topic, project, command, plan_sha256):
    from .proximity import PRIMARY, pair_strata, require_proximity, retained_edges
    from .rq2_decomposition import follow_only
    from .rq3 import follow_bridges

    paths = load_paths(project)
    interactions, _, _, pass2_digest, reuse_key = require_retained_interfaces(paths, topic, project=project)
    path, receipt = require_proximity(paths, topic, project, pass2_digest)
    edges = retained_edges(interactions)
    cohort = cohort_variants(edges)["common"]
    induced = induce(edges, cohort)
    proximity = pair_strata(path, (PRIMARY, "overlap_percentile"))
    estimates = follow_only(induced, proximity)
    bridges = follow_bridges(induced, cohort["reply"], {pair for pair, (stratum, _) in proximity.items()
                                                        if stratum == "far"})
    output = project / "results" / f"follow_only_{topic}.json"
    output.parent.mkdir(exist_ok=True)
    write_json(output, {
        "synthetic": False, "topic": topic, "branch": "follow_only", "effect_units": "proportion",
        "common_cohort_accounts": len(cohort["reply"]),
        "low_overlap_bridges": bridges,
        "generation": generation_record(project, command, config_names=("pass2.toml",),
                                        plan_sha256=plan_sha256,
                                        pass1_reuse_key=reuse_key, pass2_manifest_sha256=pass2_digest,
                                        proximity_sha256=receipt["pairs_sha256"]),
        **estimates,
    })
    print(f"results/{output.name}")
