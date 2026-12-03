"""Resume the primary analysis and render exhibits from saved real results."""

from .analysis_freeze import G2_TOPICS, follow_only_topic, has_frozen_marker, require_topic_decision
from .config import PROJECT_ROOT, load_paths
from .pass1_state import read_json, write_json
from .private_paths import coding_paths
from .results_manifest import write_manifest


def approved_topic(project, topic=None):
    plan = (project / "analysis_plan.md").read_text(encoding="utf-8-sig")
    if not has_frozen_marker(plan):
        raise RuntimeError("Missing input: an affirmative FROZEN marker in analysis_plan.md.")
    return require_topic_decision(plan, topic)


def figures(project=PROJECT_ROOT, *, fixtures=False, output_dir=None):
    from .report_figures import render

    if fixtures:
        return render(project, output_dir or project / "figures" / "fixtures", fixtures=True)
    plan = (project / "analysis_plan.md").read_text(encoding="utf-8-sig")
    if not has_frozen_marker(plan):
        raise RuntimeError("Missing input: an affirmative FROZEN marker in analysis_plan.md.")
    fallback = follow_only_topic(plan)
    topics = []
    if not fallback:
        primary = require_topic_decision(plan)
        topics.append(primary)
        for topic in G2_TOPICS:
            if topic != primary:
                try:
                    topics.append(require_topic_decision(plan, topic))
                except RuntimeError:
                    pass
    paths = render(project, output_dir or project / "figures", topics=topics, fallback=fallback)
    if topics and output_dir is None:
        from .rq1_synthetic import draw_figures as draw_rq1
        from .rq2_synthetic import _figure as draw_rq2
        from .rq3_synthetic import draw_figures as draw_rq3

        for stem, draw in (("rq1", draw_rq1), ("rq3", draw_rq3)):
            alias = project / "results" / f"{stem}.json"
            if alias.is_file() and read_json(alias).get("topic") == topics[0]:
                draw(project, real=True)
        reaction = project / "results" / f"rq2_evaluation_{topics[0]}.json"
        if reaction.is_file() and read_json(reaction).get("topic") == topics[0]:
            draw_rq2(reaction, project / "figures/rq2.png", real=True)
    return paths


def run_all(topic=None, stance=None, *, teammate, project=PROJECT_ROOT):
    from .analysis_inputs import require_analysis_inputs
    from .coding_roster import load_roster
    from .core import run_core
    from .proximity import require_proximity
    from .rq2 import coding_return, directories, evaluate, generate_sheets, publish_evaluation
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
    result = publish_evaluation(project, coding, primary, result, command="python -m wtad all")
    write_json(project / "results/rq2.json", result)
    plan = (project / "analysis_plan.md").read_text(encoding="utf-8-sig")
    for topic in G2_TOPICS:
        if topic != primary:
            try:
                require_topic_decision(plan, topic)
            except RuntimeError:
                continue
            run_core(topic, project=project, require_g2=True, include_nulls=True)
            run_real(topic, project=project)
    figures(project)
    write_manifest(project)
