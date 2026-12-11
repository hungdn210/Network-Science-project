"""Run the final archive analysis in dependency order."""

import subprocess
import sys
from time import perf_counter

from .analysis_freeze import G2_TOPICS as TOPICS


def _topic_steps(command, *options, suffix=""):
    return tuple((f"{command}{suffix}-{topic}", ("-m", "wtad", command, "--topic", topic, *options))
                 for topic in TOPICS)


FINAL_STEPS = (
    *((name, ("-m", "wtad", name)) for name in ("data", "pass1", "pass1-reconcile", "pass2", "follow-index")),
    *_topic_steps("proximity"),
    *_topic_steps("follow-only"),
    ("topic-overlap", ("-m", "wtad", "topic-overlap")),
    *_topic_steps("network-description"),
    *_topic_steps("follow-null"),
    *_topic_steps("follow-exploratory"),
    *_topic_steps("follow-null-exploratory", "--population", "cohort", suffix="-cohort"),
    *_topic_steps("follow-null-exploratory", "--population", "all", suffix="-all"),
    ("comparison-extract", ("-m", "wtad", "comparison-extract")),
    *_topic_steps("comparison"),
    *_topic_steps("comparison-null"),
    *_topic_steps("period-split"),
    *_topic_steps("follow-bridge-matched"),
    ("follow-figures", ("-m", "wtad", "follow-figures")),
    ("topic-comparison", ("scripts/topic_comparison.py",)),
    ("results-manifest", ("-m", "wtad", "results-manifest")),
)


def _run_step(arguments, project):
    return subprocess.run([sys.executable, *arguments], cwd=project).returncode


def run_final(project, *, start=None, dry_run=False):
    names = [name for name, _ in FINAL_STEPS]
    for name, arguments in FINAL_STEPS[names.index(start) if start else 0:]:
        print(f"[{name}] python {' '.join(arguments)}", flush=True)
        if dry_run:
            continue
        before = perf_counter()
        try:
            code = _run_step(arguments, project)
        except (OSError, KeyboardInterrupt):
            code = 1
        print(f"[{name}] {(perf_counter() - before) / 60:.2f} minutes", flush=True)
        if code:
            print(f"final: {name} failed (exit {code}). Resume with --from {name}.", file=sys.stderr)
            return 1

    print("Communities (with the private partition CSV, for each topic): "
          "python -m wtad follow-communities --topic TOPIC --communities PATH.csv")
    print("December sample (with the finished private database, for each topic): "
          "python -m wtad live-analysis --topic TOPIC")
    return 0
