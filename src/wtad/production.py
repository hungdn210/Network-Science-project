"""Resume the primary analysis and render exhibits from saved real results."""

from .analysis_freeze import has_frozen_marker, require_topic_decision
from .config import PROJECT_ROOT, load_paths
from .pass1_state import file_sha256, read_json, write_json
from .private_paths import coding_paths
from .results_manifest import generation_record, write_manifest


def approved_topic(project, topic=None):
    plan = (project / "analysis_plan.md").read_text(encoding="utf-8-sig")
    if not has_frozen_marker(plan):
        raise RuntimeError("Missing input: an affirmative FROZEN marker in analysis_plan.md.")
    return require_topic_decision(plan, topic)


def figures(project=PROJECT_ROOT):
    from .rq1_synthetic import draw_figures as draw_rq1
    from .rq2_synthetic import _figure as draw_rq2
    from .rq3_synthetic import draw_figures as draw_rq3

    topic = approved_topic(project)
    for name in ("rq1", "rq2", "rq3"):
        path = project / "results" / f"{name}.json"
        if not path.is_file():
            raise RuntimeError(f"Missing real result: results/{name}.json. Run the approved analysis first.")
        result = read_json(path)
        if result.get("synthetic") is not False or result.get("topic") != topic:
            raise ValueError(f"results/{name}.json must be a real result for the selected primary topic.")
    draw_rq1(project, real=True)
    draw_rq3(project, real=True)
    draw_rq2(project / "results/rq2.json", project / "figures/rq2.png", real=True)
    print("Rebuilt RQ1, RQ2 and RQ3 figures from the real results.")


def run_all(topic=None, stance=None, *, teammate, project=PROJECT_ROOT):
    from .analysis_inputs import require_analysis_inputs
    from .coding_roster import load_roster
    from .core import run_core
    from .proximity import require_proximity
    from .rq2 import coding_return, directories, evaluate, generate_sheets
    from .rq3 import run_real

    primary = approved_topic(project)
    if topic is not None and topic != primary:
        raise ValueError("Run all for the approved primary topic.")
    inputs = require_analysis_inputs(primary, stance, project=project, require_g2=True)
    source = load_paths(project)
    coding = coding_paths(source, project)
    roster = load_roster(project)
    _, keys = directories(coding, primary)
    inputs.stance_rows()
    proximity, _ = require_proximity(source, primary, project, inputs.provenance["pass2_manifest_sha256"])
    generate_sheets(coding, primary, inputs.stance, teammate, inputs.provenance["plan_sha256"], source=source,
                    proximity=proximity, users=inputs.users, minimum=inputs.min_evidence, roster=roster, project=project)
    if not (keys / "pre_adjudication.json").is_file() and not all(
            coding_return(coding, primary, role, person, required=False) for role, person in roster["rq2"].items()):
        raise RuntimeError(f"Complete both RQ2 coding returns in {coding.derived / 'inbox'}, then rerun all with the same allocation.")
    run_core(primary, inputs.stance, project=project, require_g2=True, include_nulls=True)
    run_real(primary, inputs.stance, project=project)
    result = evaluate(coding, primary, roster=roster)
    write_json(project / "results/rq2.json", result | {"synthetic": False, "generation": generation_record(
        project, "python -m wtad all", **inputs.provenance, sample_sha256=file_sha256(keys / "sample.json"))})
    figures(project)
    write_manifest(project)
