"""Rebuild the RQ1 estimators and intervals required by G3."""

import numpy as np

from .analysis_inputs import ANALYSIS_CONFIGS, require_analysis_inputs
from .config import PROJECT_ROOT, load_paths, load_project
from .pass1_state import write_json
from .private_paths import coding_paths
from .results_manifest import generation_record
from .rq1 import prepare_inputs
from .rq1_synthetic import SEED, estimate_rq1


def run_core(topic=None, stance=None, *, project=PROJECT_ROOT, command="python -m wtad core", require_g2=False,
             include_nulls=False, include_sensitivities=True, coverage_exclusions=None):
    source = require_analysis_inputs(topic, stance, project=project, require_g2=require_g2)
    stance_rows = source.stance_rows()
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
    output = project / "results/rq1.json"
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
    primary = result["pooled_pair_lpm"]["contrasts"]["reply_minus_repost"]
    print(f"results/rq1.json ({source.topic})")
    if primary["ci95_pp"] is None:
        raise RuntimeError("RQ1 reply-minus-repost dyadic 95% interval is undefined. G3 rebuild is incomplete.")
    lower, upper = primary["ci95_pp"]
    print(f"RQ1 reply-minus-repost: {primary['effect_pp']:.4f} pp (dyadic 95% CI {lower:.4f}, {upper:.4f})")
