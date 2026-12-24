"""Command-line entry points shared with the Makefile."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .coding_roster import INTAKE_STAGES
from .config import PROJECT_ROOT, load_paths, load_project
from .final import FINAL_STEPS, run_final

ANALYSIS_TARGETS = ("core", "supporting", "figures", "all")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="target", required=True)
    invocation = sys.argv[1:] if argv is None else argv
    topics = ("israel_palestine", "russia_ukraine")
    for target in ("test", "data", *ANALYSIS_TARGETS):
        command = subcommands.add_parser(target)
        if target == "test":
            mode = command.add_mutually_exclusive_group()
            mode.add_argument("--all", action="store_true", help="Include slow tests")
            mode.add_argument("--env-matrix", action="store_true", help="Run the default suite with two inherited data roots")
        elif target == "supporting":
            mode = command.add_mutually_exclusive_group()
            mode.add_argument("--s1", action="store_true", help="Run the authored weekly S1 series")
            mode.add_argument("--s2", action="store_true", help="Run the Twitter 2010 benchmark")
            command.add_argument("--synthetic", action="store_true", help="Use invented S1 events")
            command.add_argument("--coverage-exclusions", type=Path, help="Private file with one omitted-account ID per line")
        if target in ("core", "supporting", "all"):
            command.add_argument("--topic", choices=topics, help="Frozen primary topic")
            command.add_argument("--stance", type=Path, help="Approved stance Parquet")
        if target == "core":
            command.add_argument("--coverage-exclusions", type=Path,
                                 help="Private list of accounts with CSV omissions")
        if target == "figures":
            command.add_argument("--fixtures", action="store_true", help="Render using public synthetic and dry-run aggregates")
            command.add_argument("--output-dir", type=Path, help="Figure directory (default: figures/)")
        if target == "all":
            command.add_argument("--teammate", choices=("all", "half"), help="Override the RQ2 allocation in config/rq2.toml")
    subcommands.add_parser("kappa-validation", help="Simulate coder agreement bias and interval coverage")
    subcommands.add_parser("follow-index", help="Build the private Failla v3 outgoing follow index")
    proximity = subcommands.add_parser("proximity", help="Score retained pairs and report blinded feasibility")
    proximity.add_argument("--topic", required=True, choices=topics)
    proximity.add_argument("--aggregate-only", action="store_true",
                           help="Add the follow edge count to an existing aggregate without scoring pairs")
    follow = subcommands.add_parser("follow-only", help="Run the approved follow-only RQ1 and RQ2 analyses")
    follow.add_argument("--topic", required=True, choices=topics)
    subcommands.add_parser("topic-overlap", help="Count shared cohort accounts, posts, authors and directed pairs")
    follow_null = subcommands.add_parser("follow-null", help="Run the fixed-degree follow null for RQ1")
    follow_null.add_argument("--topic", required=True, choices=topics)
    follow_null.add_argument("--pilot", action="store_true", help="Time two draws per chain without estimating the gap")
    subcommands.add_parser("live-harvest", help="Collect the December Jetstream sample")
    live_follows = subcommands.add_parser("live-follows", help="Download the sampled accounts' public follow lists")
    live_follows.add_argument("--topic", choices=topics, default=topics[0])
    live_follows.add_argument("--limit", type=int)
    live_support = subcommands.add_parser("live-support", help="Count December sample support without scoring pairs")
    live_support.add_argument("--topic", required=True, choices=topics)
    live_analysis = subcommands.add_parser("live-analysis", help="Estimate the December sample contrasts")
    live_analysis.add_argument("--topic", required=True, choices=topics)
    live_mode = live_analysis.add_mutually_exclusive_group()
    live_mode.add_argument("--incomplete", action="store_true", help="Allow pending accounts from 23 December UTC")
    live_mode.add_argument("--pilot", action="store_true", help="Run a short analysis on a marked synthetic sample")
    live_exploratory = subcommands.add_parser("live-exploratory", help="Run the section 16 December comparisons")
    live_exploratory.add_argument("--topic", required=True, choices=topics)
    live_exploratory.add_argument("--pilot", action="store_true", help="Use a marked synthetic sample")
    exploratory_null = subcommands.add_parser("follow-null-exploratory", help="Replay the follow null for exploratory RQ1 contrasts")
    exploratory_null.add_argument("--topic", required=True, choices=topics)
    exploratory_null.add_argument("--population", choices=("cohort", "all"), default="cohort")
    subcommands.add_parser("comparison-extract", help="Extract private comparison posts and reactions")
    for target, help_text in (("comparison", "Compare retained topic posts with other English posts"),
                              ("comparison-null", "Run the fixed-degree follow null for paired comparison posts"),
                              ("period-split", "Compare topic posts before and from 6 February 2024")):
        subcommands.add_parser(target, help=help_text).add_argument("--topic", required=True, choices=topics)
    exploratory = subcommands.add_parser("follow-exploratory", help="Run exploratory follow-only RQ1 and RQ2 checks")
    exploratory.add_argument("--topic", required=True, choices=topics)
    bridge_matched = subcommands.add_parser("follow-bridge-matched", help="Compare distant partner shares within training degree bins")
    bridge_matched.add_argument("--topic", required=True, choices=topics)
    communities = subcommands.add_parser("follow-communities", help="Measure reaction crossing between follow communities")
    communities.add_argument("--topic", required=True, choices=topics)
    communities.add_argument("--communities", required=True, type=Path)
    communities.add_argument("--runs", type=Path)
    communities.add_argument("--output-dir", type=Path, help="Result directory (default: results/)")
    follow_figures = subcommands.add_parser("follow-figures", help="Plot the aggregate follow-only results")
    follow_figures.add_argument("--output-dir", type=Path, help="Figure directory (default: figures/)")
    final = subcommands.add_parser("final", help="Rebuild the final archive analysis for both topics")
    final.add_argument("--dry-run", action="store_true", help="Print the commands without running them")
    final.add_argument("--from", dest="start", metavar="STEP", choices=[name for name, _ in FINAL_STEPS],
                       help="Start at the named step shown in the run listing")
    compare = subcommands.add_parser("compare-results", help="Compare rebuilt JSON with the saved result values")
    compare.add_argument("--baseline", required=True, type=Path, metavar="DIR")
    dry_run = subcommands.add_parser("dry-run", help="Time production stages using only random labels")
    dry_run.add_argument("--topic", choices=topics, required=True)
    dry_run.add_argument("--random-labels", action="store_true", required=True)
    dry_run.add_argument("--seed", type=int, required=True)
    network = subcommands.add_parser("network-description", help="Describe the interaction layers with non-stance aggregates")
    network.add_argument("--topic", choices=topics, required=True)
    subcommands.add_parser("results-manifest", help="Write provenance and SHA-256 for public result artifacts")
    report = subcommands.add_parser("check-report", help="Verify numeric result citations in Markdown or LaTeX")
    report.add_argument("source", type=Path)
    report.add_argument("--allow-missing", action="store_true", help="List missing tag paths without failing")
    report.add_argument("--allow-warnings", action="store_true",
                        help="List untagged-number warnings without failing, after you have reviewed them")
    report.add_argument("--render", type=Path, metavar="OUTPUT",
                        help="Write a filled report, using the frozen branch for conditional blocks")
    rebuild = subcommands.add_parser("rebuild-check", help="Compare rebuilt outputs with a saved manifest")
    rebuild.add_argument("--manifest", type=Path, default=PROJECT_ROOT / "results/MANIFEST.json")
    rebuild.add_argument("--results-dir", type=Path, default=PROJECT_ROOT / "results")
    selection = rebuild.add_mutually_exclusive_group()
    selection.add_argument("--only", action="append", default=[], metavar="FILE",
                           help="Check only this JSON file (repeatable)")
    selection.add_argument("--synthetic", action="store_true",
                           help="Check all synthetic results and figures in the manifest")
    package = subcommands.add_parser("package", help="Write the public submission archive")
    package.add_argument("--dry-run", action="store_true", help="List the validated members and their sizes")
    package.add_argument("--report", type=Path, metavar="PATH.pdf", help="Include the final report PDF")
    diagnostics = subcommands.add_parser("null-diagnostics", help="Run synthetic directed-null diagnostics")
    mode = diagnostics.add_mutually_exclusive_group(required=True)
    mode.add_argument("--synthetic", action="store_true", help="Run and plot the synthetic chains")
    mode.add_argument("--benchmark", action="store_true", help="Measure throughput at one million arcs")
    mode.add_argument("--figures-only", action="store_true", help="Plot the existing synthetic result")
    for target, help_text in (("rq1", "Run RQ1 estimates and inference"),
                              ("rq3", "Run the RQ3 held-out bridge analysis")):
        command = subcommands.add_parser(target, help=help_text)
        mode = command.add_mutually_exclusive_group()
        mode.add_argument("--synthetic", action="store_true", help="Generate synthetic results and figures")
        mode.add_argument("--figures-only", action="store_true", help="Plot the saved synthetic result")
        mode.add_argument("--real", action="store_true", help="Run the approved real-data analysis")
        command.add_argument("--stance", type=Path, metavar="PATH", help="Approved private stance interface")
        command.add_argument("--topic", choices=topics, help="Topic approved in the blinded decision")
    rq2 = subcommands.add_parser("rq2", help="Validate RQ2 sampling and coding on invented events")
    rq2.add_argument("--synthetic", required=True, action="store_true")
    rq2_sheets = subcommands.add_parser("rq2-sheets", help="Generate private blind RQ2 coding sheets")
    rq2_sheets.add_argument("--topic", choices=topics, help="Process only this topic (default: topics with stance files)")
    rq2_sheets.add_argument("--stance", type=Path, help="Approved stance Parquet for a single --topic")
    rq2_sheets.add_argument("--teammate", choices=("all", "half"), help="Override the allocation in config/rq2.toml")
    rq2_eval = subcommands.add_parser("rq2-eval", help="Evaluate private pre-adjudication RQ2 labels")
    rq2_eval.add_argument("--topic", choices=topics, help="Process only this topic (default: topics with samples)")
    stance = subcommands.add_parser("stance", help="Run the stance workflow on invented data")
    stance.add_argument("--synthetic", required=True, action="store_true")
    sheets = subcommands.add_parser("stance-sheets", help="Generate private blind stance sheets")
    sheets.add_argument("--stage", required=True, choices=("pilot", "dev", "heldout"))
    sheets.add_argument("--topic", choices=topics, help="Required for held-out sampling")
    sheets.add_argument("--thresholds", type=Path, default=PROJECT_ROOT / "config/stance_thresholds.toml",
                        help="Approved threshold TOML")
    outboxes = subcommands.add_parser("coding-outboxes", help="Build the private coder outboxes and inbox folders")
    outboxes.add_argument("--require-initial", action="store_true",
                          help="Require both topics' pilot, development, topicality and hand-trace templates")
    intake = subcommands.add_parser("intake", help="Validate and archive coding returns in the private inbox")
    intake.add_argument("--person", required=True)
    intake.add_argument("--stage", choices=INTAKE_STAGES)
    intake.add_argument("--topic", choices=topics)
    fit = subcommands.add_parser("stance-fit", help="Propose thresholds using only completed development sheets")
    fit.add_argument("--topic", choices=topics, required=True)
    predict = subcommands.add_parser("stance-predict", help="Score the eligible users with frozen development cutoffs")
    predict.add_argument("--topic", choices=topics, required=True)
    predict.add_argument("--thresholds", type=Path, default=PROJECT_ROOT / "config/stance_thresholds.toml",
                         help="Approved threshold TOML")
    feasibility = subcommands.add_parser("g2-feasibility", help="Write the private blinded G2 feasibility receipt")
    feasibility.add_argument("--topic", choices=topics, required=True)
    feasibility.add_argument("--thresholds", type=Path, default=PROJECT_ROOT / "config/stance_thresholds.toml",
                             help="Approved threshold TOML used for the predictions")
    evaluate = subcommands.add_parser("stance-eval", help="Evaluate independently completed stance sheets")
    evaluate.add_argument("--stage", choices=("pilot", "dev", "heldout"), required=True)
    evaluate.add_argument("--topic", choices=topics, required=True)
    evaluate.add_argument("--publish", action="store_true", help="Publish the aggregate agreement and validation results")
    verify = subcommands.add_parser("stance-verify", help="Check the final minority verification and held-out precision")
    verify.add_argument("--topic", choices=topics, required=True)
    verify.add_argument("--next-batch-size", type=int, help="Maximum accounts in the next supplementary coding batch")
    gate = subcommands.add_parser("gate-g2", help="Evaluate the blinded measurement gate")
    decision = subcommands.add_parser("g2-decision", help="Print the frozen branch from both blinded G2 receipts")
    decision.add_argument("--date", required=True, help="Decision date (YYYY-MM-DD)")
    decision.add_argument("--publish", action="store_true", help="Also publish the aggregate G2 verdicts for the report")
    gate.add_argument("--topic", choices=topics, required=True)
    gate.add_argument("--feasibility", type=Path, help="Blinded G2 feasibility JSON when development reliability passes")
    gate.add_argument("--thresholds", type=Path, default=PROJECT_ROOT / "config/stance_thresholds.toml",
                      help="Approved threshold TOML used for the predictions")
    rehearsal = subcommands.add_parser("rehearse-g2", help="Run G2 with synthetic labels in private scratch storage")
    rehearsal.add_argument("--source", type=Path, required=True, help="Read-only archive root")
    rehearsal.add_argument("--workspace", type=Path, required=True,
                           help="Empty or absent private directory outside repositories and the archive")
    rehearsal.add_argument("--mode", choices=("pass", "fail"), default="pass")
    rehearsal.add_argument("--keep", action="store_true", help="Retain the private rehearsal files")
    brief = subcommands.add_parser("cp1-brief", help="Write the aggregate-only CP1 handout")
    brief.add_argument("--results-dir", type=Path, help="Read published JSON from this directory")
    brief.add_argument("--demo", action="store_true", help="Use prefix aggregates and write a separate DEMO handout")
    topicality = subcommands.add_parser("topicality-eval", help="Evaluate a completed private dictionary audit")
    topicality.add_argument("--topic", choices=topics, required=True)
    for target, help_text in (
        ("pass1", "Stream the posts archive to Parquet"),
        ("pass1-reconcile", "Reconcile finished pass 1 tables with the publisher's CSV"),
        ("pass2", "Join targets and build the blinded topical study populations"),
    ):
        command = subcommands.add_parser(target, help=help_text)
        command.add_argument("--limit-members", type=int, metavar="N",
                             help="Use a separate prefix run of at most N timeline members.")
        command.add_argument("--trial-suffix", default="", metavar="LETTERS",
                             help="Append a suffix to the prefix run directory name.")
        if target == "pass1":
            command.add_argument("--workers", type=int, choices=range(1, 7), metavar="N",
                                 help="Use 1 to 6 extraction workers (default in config/pass1.toml).")
    args = parser.parse_args(invocation)
    if args.target == "rehearse-g2":
        from .g2_rehearsal import rehearse

        return rehearse(args.source, args.workspace, args.mode, keep=args.keep)
    if args.target == "final":
        return run_final(PROJECT_ROOT, start=args.start, dry_run=args.dry_run)
    if args.target in {"rebuild-check", "compare-results", "package"}:
        try:
            if args.target == "rebuild-check":
                from .rebuild import rebuild_check

                return rebuild_check(args.manifest, args.results_dir, args.only, synthetic=args.synthetic)
            if args.target == "compare-results":
                from .rebuild import compare_results

                return compare_results(PROJECT_ROOT / "results", args.baseline)
            from .submission import write_package

            return write_package(PROJECT_ROOT, args.report, dry_run=args.dry_run)
        except (OSError, ValueError, KeyError, ArithmeticError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
    if args.target == "dry-run":
        from .dry_run import run_dry_run

        try:
            run_dry_run(args.topic, args.seed)
        except Exception:
            # Keep failure output independent of data and intermediate results.
            parser.exit(1, "dry-run: failed to complete the blinded workload. Check the private Pass 2 interfaces and environment.\n")
        return 0
    if args.target == "network-description":
        from .network_description import run_network_description

        try:
            run_network_description(args.topic, project=PROJECT_ROOT)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError):
            parser.exit(1, "network-description: expected full-archive Pass 2 interfaces with the allowed non-stance schema.\n")
        return 0
    if args.target in {"figures", "all"}:
        from . import production

        try:
            if args.target == "figures":
                production.figures(fixtures=args.fixtures, output_dir=args.output_dir)
            else:
                production.run_all(args.topic, args.stance, teammate=args.teammate)
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target == "g2-decision":
        from .analysis_freeze import G2_TOPICS, decision_lines, has_frozen_marker
        from .private_paths import coding_paths
        from .stance_workflow import publish_gate, read_gate

        try:
            contents = (PROJECT_ROOT / "analysis_plan.md").read_text(encoding="utf-8-sig")
            if not has_frozen_marker(contents):
                raise RuntimeError("Record the analysis-plan freeze before resolving G2.")
            private = coding_paths(load_paths())
            receipts = {topic: read_gate(private, topic) for topic in G2_TOPICS}
            lines = decision_lines(receipts, args.date)
            if args.publish:
                for topic, receipt in receipts.items():
                    publish_gate(PROJECT_ROOT, private, topic, receipt,
                                 f"python -m wtad g2-decision --date {args.date} --publish")
            print("\n".join(lines))
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            parser.exit(1, f"g2-decision: {error}\n")
        return 0
    if args.target == "follow-figures":
        from .follow_figures import render

        try:
            render(PROJECT_ROOT, args.output_dir or PROJECT_ROOT / "figures")
        except (OSError, ValueError, KeyError) as error:
            parser.exit(1, f"follow-figures: {error}\n")
        return 0
    if args.target in {"live-harvest", "live-follows", "live-support", "live-analysis", "live-exploratory"}:
        from sqlite3 import Error as SQLiteError

        try:
            if args.target == "live-harvest":
                from .live.harvest import run

                run(PROJECT_ROOT)
            elif args.target == "live-follows":
                from .live.follows import run

                run(args.topic, limit=args.limit, project=PROJECT_ROOT)
            elif args.target == "live-support":
                from .live.support import run

                run(args.topic, project=PROJECT_ROOT)
            elif args.target == "live-analysis":
                from .live.analysis import run

                print(run(args.topic, incomplete=args.incomplete, pilot=args.pilot, project=PROJECT_ROOT).name)
            else:
                from .live.exploratory import run

                print(run(args.topic, pilot=args.pilot, project=PROJECT_ROOT).name)
        except (OSError, ValueError, RuntimeError, SQLiteError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target == "follow-null":
        from .follow_null import run_follow_null

        try:
            print(run_follow_null(args.topic, project=PROJECT_ROOT, pilot=args.pilot))
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            parser.exit(1, f"follow-null: {error}\n")
        return 0
    if args.target == "follow-null-exploratory":
        from .follow_null_exploratory import run_follow_null_exploratory

        try:
            print(run_follow_null_exploratory(args.topic, population=args.population, project=PROJECT_ROOT))
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            parser.exit(1, f"follow-null-exploratory: {error}\n")
        return 0
    if args.target in {"comparison-extract", "comparison", "comparison-null", "period-split"}:
        try:
            if args.target == "comparison-extract":
                from .comparison_extract import run_comparison_extract

                output = run_comparison_extract(load_paths(PROJECT_ROOT), project=PROJECT_ROOT)
                print(f"comparison-extract: wrote or reused comparison/{output.name}")
            else:
                if args.target == "comparison":
                    from .comparison import run_comparison as run
                elif args.target == "comparison-null":
                    from .comparison_null import run_comparison_null as run
                else:
                    from .period_split import run_period_split as run
                print(f"results/{run(args.topic, project=PROJECT_ROOT).name}")
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target == "follow-communities":
        from .follow_communities import run_follow_communities

        try:
            output = run_follow_communities(args.topic, args.communities, args.runs,
                                            project=PROJECT_ROOT, output_dir=args.output_dir)
            print(f"follow-communities: wrote {output.name}")
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            parser.exit(1, f"follow-communities: {error}\n")
        return 0
    if args.target == "follow-bridge-matched":
        from .follow_bridge_matched import run_follow_bridge_matched

        try:
            output = run_follow_bridge_matched(args.topic, project=PROJECT_ROOT)
            print(f"results/{output.name}")
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            parser.exit(1, f"follow-bridge-matched: {error}\n")
        return 0
    if args.target in {"follow-index", "proximity"}:
        import json
        from duckdb import Error as DuckDBError

        from .follow_index import build_index
        from .proximity import refresh_proximity_aggregate, run_proximity

        try:
            paths = load_paths()
            if args.target == "follow-index":
                report = build_index(paths, PROJECT_ROOT)
            elif args.aggregate_only:
                report = refresh_proximity_aggregate(paths, args.topic, PROJECT_ROOT)
            else:
                report = run_proximity(paths, args.topic, PROJECT_ROOT)
                report = {key: value for key, value in report.items() if key != "thresholds"}
            print(json.dumps(report, sort_keys=True))
        except (OSError, ValueError, RuntimeError, KeyError, DuckDBError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target in {"core", "follow-only", "topic-overlap", "follow-exploratory", "kappa-validation", "results-manifest",
                       "check-report", "supporting"}:
        command = subprocess.list2cmdline(["python", "-m", "wtad", *invocation])
        try:
            if args.target == "follow-only":
                from .follow_only import run_follow_only

                run_follow_only(args.topic, project=PROJECT_ROOT, command=command)
                return 0
            if args.target == "topic-overlap":
                from .topic_overlap import run_topic_overlap

                run_topic_overlap(project=PROJECT_ROOT, command=command)
                return 0
            if args.target == "follow-exploratory":
                from .follow_exploratory import run_follow_exploratory

                run_follow_exploratory(args.topic, project=PROJECT_ROOT, command=command)
                return 0
            if args.target == "core":
                from .core import run_core

                run_core(args.topic, args.stance, command=command, require_g2=True, include_nulls=True,
                         coverage_exclusions=args.coverage_exclusions)
                return 0
            if args.target == "kappa-validation":
                from .kappa_validation import run_validation

                run_validation()
                return 0
            if args.target == "results-manifest":
                from .results_manifest import write_manifest

                write_manifest()
                return 0
            if args.target == "check-report":
                from .report_checker import check_report, is_unresolved, is_warning

                checked, issues = check_report(args.source, allow_missing=args.allow_missing, render_to=args.render,
                                               allow_warnings=args.allow_warnings)
                for issue in issues:
                    print(issue, file=sys.stderr)
                unresolved = sum(map(is_unresolved, issues))
                warnings = sum(map(is_warning, issues)) if args.allow_warnings else 0
                errors = len(issues) - unresolved - warnings
                suffix = f", {unresolved} unresolved" if args.allow_missing else ""
                suffix += f", {warnings} reviewed warnings" if args.allow_warnings else ""
                print(f"check-report: {checked} markers, {errors} issues{suffix}")
                return int(bool(errors))
            if args.s1:
                from .s1 import run_s1

                if args.synthetic and (args.topic or args.stance or args.coverage_exclusions):
                    parser.error("Real-data S1 inputs cannot be combined with --synthetic.")
                run_s1(synthetic=args.synthetic, topic=args.topic, stance=args.stance,
                       coverage_exclusions=args.coverage_exclusions, command=command)
                return 0
            if args.synthetic or args.topic or args.stance or args.coverage_exclusions:
                parser.error("S1 options require --s1.")
        except (OSError, ValueError, RuntimeError, KeyError, ArithmeticError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
    if args.target == "cp1-brief":
        from .cp1_brief import write_brief

        try:
            return write_brief(args.results_dir or PROJECT_ROOT / "results", PROJECT_ROOT / "checkpoints",
                               demo=args.demo)
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.exit(1, f"cp1-brief: {error}\n")
    if args.target == "coding-outboxes":
        from .coding_outboxes import run_cli

        try:
            run_cli(args.require_initial)
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            parser.exit(1, f"coding-outboxes: {error}\n")
        return 0
    if args.target == "intake":
        from .coding_intake import run_cli

        try:
            return run_cli(args.person, args.stage, args.topic)
        except (OSError, ValueError, RuntimeError) as error:
            parser.exit(1, f"intake: {error}\n")
    if args.target == "topicality-eval":
        from .topicality import run_cli

        try:
            run_cli(args.topic)
        except (OSError, ValueError, KeyError) as error:
            parser.exit(1, f"topicality-eval: {error}\n")
        return 0
    if args.target in {"rq2", "rq2-sheets", "rq2-eval"}:
        from duckdb import Error as DuckDBError

        from .rq2 import run_cli

        try:
            run_cli(args)
        except (OSError, ValueError, RuntimeError, KeyError, DuckDBError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target == "stance-verify":
        from duckdb import Error as DuckDBError

        from .stance_verification import run_verification

        try:
            run_verification(args.topic, args.next_batch_size)
        except (OSError, ValueError, RuntimeError, KeyError, DuckDBError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target in {"stance", "stance-sheets", "stance-fit", "stance-predict", "stance-eval", "g2-feasibility",
                       "gate-g2"}:
        from duckdb import Error as DuckDBError

        from .stance_workflow import run_cli

        try:
            run_cli(args)
        except (OSError, ValueError, RuntimeError, KeyError, DuckDBError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target == "supporting" and args.s2:
        from .s2 import run_s2

        try:
            run_s2()
        except (OSError, ValueError, RuntimeError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target in {"rq1", "rq3"}:
        if (args.stance is not None or args.topic is not None) and (args.synthetic or args.figures_only):
            parser.error("--stance and --topic apply to real-data execution")
        try:
            if args.synthetic or args.figures_only:
                if args.target == "rq1":
                    from . import rq1_synthetic as analysis
                else:
                    from . import rq3_synthetic as analysis
                if args.synthetic:
                    analysis.run_synthetic()
                else:
                    analysis.draw_figures()
            else:
                command = subprocess.list2cmdline(["python", "-m", "wtad", *invocation])
                if args.target == "rq1":
                    from .core import run_core

                    run_core(args.topic, args.stance, command=command, require_g2=True, include_nulls=True,
                             include_sensitivities=False, include_follow=False)
                else:
                    from .rq3 import run_real

                    run_real(args.topic, args.stance, command=command)
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target == "null-diagnostics":
        from .null_diagnostics import run_diagnostics_target
        try:
            run_diagnostics_target(benchmark=args.benchmark, figures_only=args.figures_only)
        except (OSError, ValueError, RuntimeError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
        return 0
    if args.target in {"pass1", "pass1-reconcile", "pass2"}:
        if args.limit_members is not None and args.limit_members < 1:
            parser.error("--limit-members must be positive")
        try:
            paths = load_paths()
            if args.target == "pass2":
                from .pass2 import run_pass2
                report, destination = run_pass2(paths, args.limit_members, trial_suffix=args.trial_suffix)
                print(f"{report['scope_note']}: {report['input_rows']['actions']:,} candidates, "
                      f"{report['elapsed_seconds']:.2f} seconds")
                print(destination)
                return 0
            if args.target == "pass1":
                from .pass1 import pass1_directory, run_pass1
                manifest = run_pass1(paths, args.limit_members, trial_suffix=args.trial_suffix,
                                     workers=args.workers)
                print(f"{manifest['scope']}: {manifest['row_counts']['posts']:,} posts, "
                      f"{manifest['row_counts']['invalid_rows']:,} invalid rows, "
                      f"{manifest['members']:,} members, {manifest['last_invocation_seconds']:.2f} seconds")
                print(pass1_directory(paths, args.limit_members, args.trial_suffix) / "pass1_manifest.json")
                return 0
            from .pass1_reconcile import reconcile
            summary, destination = reconcile(paths, args.limit_members, trial_suffix=args.trial_suffix)
            print(f"{summary['scope']}: {summary['posts']['rows']:,} posts, "
                  f"{summary['interactions']['csv_rows']:,} CSV rows, "
                  f"{summary['reconciliation_seconds']:.2f} seconds")
            print(destination)
            stop = False
            if summary["id_space"]["stop_the_line"]:
                print("Stop: at least one matched reference disagrees with its recorded author.",
                      file=sys.stderr)
                stop = True
            invalid = summary["invalid_rows"]
            print(f"Invalid rows: {invalid['rows']:,} of {invalid['input_rows']:,} "
                  f"({invalid['by_error_class']})")
            if invalid["stop_the_line"]:
                print(f"Stop: invalid rows exceed {invalid['max_rows_per_million']} per million input rows.",
                      file=sys.stderr)
                stop = True
            return 2 if stop else 0
        except (OSError, ValueError, RuntimeError) as error:
            parser.exit(1, f"{args.target}: {error}\n")
    if args.target == "test":
        selection = ["-m", ""] if args.all else []
        command = [sys.executable, "-m", "pytest", "-q", *selection]
        if not args.env_matrix:
            return subprocess.call(command, cwd=PROJECT_ROOT)
        with TemporaryDirectory(prefix="wtad-env-matrix-") as scratch:
            release = Path(scratch) / "release"
            for directory in ("Failla_Rossetti_v3", "conover2011", "derived"):
                (release / directory).mkdir(parents=True)
            statuses = []
            for label, root in (("nonexistent", Path(scratch) / "missing"), ("release layout", release)):
                print(f"WTAD_DATA_ROOT ({label}) = {root}", flush=True)
                status = subprocess.call(command, cwd=PROJECT_ROOT, env=os.environ | {"WTAD_DATA_ROOT": str(root)})
                statuses.append(status)
                print(f"WTAD_DATA_ROOT ({label}) exit={status}", flush=True)
            return next((status for status in statuses if status), 0)
    if args.target == "data":
        try:
            load_project()
            paths = load_paths()
        except (OSError, ValueError) as error:
            parser.exit(1, f"Data configuration error: {error}\n")
        return subprocess.call(
            [sys.executable, str(PROJECT_ROOT / "scripts" / "download.py"),
             str(paths.raw), "--verify-only"],
            cwd=PROJECT_ROOT,
        )
    parser.exit(1, f"{args.target}: the analysis target is pending its work package.\n")
