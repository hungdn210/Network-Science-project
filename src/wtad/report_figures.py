"""Render report exhibits from saved aggregate JSON."""

from datetime import date
from math import nan

from .config import load_project
from .figure_output import save_figure
from .null_config import load_nulls
from .pass1_state import read_json
from .rq1 import LAYERS

BLUE, ORANGE, PURPLE, GRAY = "#0072b2", "#b45000", "#73569a", "#616a72"
COLUMN_WIDTH = 3.55
REPORT_STYLE = {"font.size": 9, "axes.titlesize": 9, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
                "figure.titlesize": 10, "axes.spines.top": False, "axes.spines.right": False,
                "pdf.fonttype": 42}
HEADLINE = "equal_weight_within_post"
TOPIC_NAMES = {"israel_palestine": "Israel–Palestine", "russia_ukraine": "Russia–Ukraine"}
KEY = "reply_minus_repost"


def _point(ax, y, point, interval, color=BLUE, marker="o"):
    if interval is not None:
        ax.hlines(y, *interval, color=color, lw=1.5)
    if point is not None:
        ax.plot(point, y, marker=marker, color=color, linestyle="none", markersize=4.5)
    else:
        ax.text(.02, y, "Unavailable", transform=ax.get_yaxis_transform(), color=GRAY, va="center")


def _forest(ax, rows, xlabel):
    ax.axvline(0, color=GRAY, lw=.75)
    for y, (_, point, interval, color, marker) in enumerate(rows):
        _point(ax, y, point, interval, color, marker)
    ax.set(yticks=range(len(rows)), yticklabels=[row[0] for row in rows], xlabel=xlabel)
    ax.invert_yaxis()


def _pp(value):
    return None if value is None else 100 * value


def _rq1(ax, rq1, proximity):
    main = proximity["same_post_ladder"]["estimates"][HEADLINE]
    quote = proximity["same_post_secondary_crossing"]
    rows = [
        ("Scored posts\nReply − repost", _pp(main["delta"]), main["author_bootstrap_pp"]["interval95"], BLUE, "o"),
        ("Scored posts\nQuote − repost", _pp(quote["difference"]), quote["author_bootstrap_pp"]["interval95"], BLUE, "o"),
    ]
    pooled = rq1["pooled_pair_lpm"]["contrasts"]
    for key, label in ((KEY, "Reply − repost"), ("quote_minus_repost", "Quote − repost"),
                       ("reply_minus_quote", "Reply − quote")):
        row = pooled[key]
        rows.append((f"Labelled pairs\n{label}", row["effect_pp"], row["ci95_pp"], ORANGE, "s"))
    _forest(ax, rows, "Crossing gap (percentage points)")


def _rq2(axes, proximity):
    for ax, name, row in zip(axes, ("Directed pairs", "Equal-weight shared posts"),
                             (proximity["pooled_directed_pairs"], proximity["same_post_ladder"]["estimates"][HEADLINE]),
                             strict=True):
        ax.axvline(0, color=GRAY, lw=.75)
        for y, (key, color, hatch) in enumerate((("composition", BLUE, "//"), ("within_stratum_rate", ORANGE, ".."))):
            value = _pp(row[key])
            interval = row.get("dyadic_ci95", {}).get(key)
            if value is None:
                _point(ax, y, None, None)
            else:
                ax.barh(y, value, color=color, hatch=hatch, edgecolor="white", height=.62)
                if interval is not None:
                    ax.hlines(y, *map(_pp, interval), color="#262626", lw=1.2)
        ax.set(title=name, yticks=[0, 1], yticklabels=["Composition", "Within-stratum rate"])
        ax.invert_yaxis()
    axes[-1].set_xlabel("Kitagawa component (percentage points)")


def _null(axes, references, settings):
    labels = []
    for unit, unit_label, marker in (("pair", "Pairs", "o"), ("event", "Events", "s")):
        for layer in LAYERS:
            y = len(labels)
            labels.append(f"{layer.title()} · {unit_label}")
            trials = references[layer][unit]["trials"]
            row = trials[-1] if trials else {}
            status = row.get("interval_status", "undefined")
            color = BLUE if status == "calibrated" else ORANGE
            for ax, field in zip(axes, ("rhat", "ess"), strict=True):
                _point(ax, y, row.get(field), None, color, marker if status == "calibrated" else "x")
    for ax, threshold, label in zip(axes, (settings.max_rhat, settings.min_ess),
                                     ("Split R-hat", "Effective sample size"), strict=True):
        ax.axvline(threshold, color=GRAY, ls="--", lw=.9)
        ax.set(xlabel=label, yticks=range(len(labels)), yticklabels=labels)
    axes[0].invert_yaxis()


def _retention(axes, result, rank_label):
    from matplotlib.ticker import PercentFormatter

    for ax, order in zip(axes, result["fold_orders"], strict=True):
        rows = order["removal_curve"]
        x = [row["removed_percent"] for row in rows]
        random = [row["matched_random"] for row in rows]
        low, high = zip(*(row["interval95"] or (nan, nan) for row in random), strict=True)
        ax.fill_between(x, low, high, color=BLUE, alpha=.18, label="Matched random 95% envelope")
        ax.plot(x, [row["mean"] for row in random], color=BLUE, label="Matched random mean")
        ax.plot(x, [row["high_degree_retained_share"] for row in rows], "s--", color=PURPLE, label="High-degree rank")
        ax.plot(x, [row["targeted_retained_share"] for row in rows], "o-", color=ORANGE, label=rank_label)
        ax.set(title=f"Train fold {order['training_fold']} · evaluate fold {order['evaluation_fold']}",
               xticks=x, ylim=(0, 1.02))
        ax.xaxis.set_major_formatter(PercentFormatter(100, decimals=0))
        ax.yaxis.set_major_formatter(PercentFormatter(1))
    axes[0].legend(loc="best", fontsize=8)
    axes[-1].set_xlabel("Eligible accounts removed")


def _s1(axes, result):
    from matplotlib.dates import DateFormatter, MonthLocator
    from matplotlib.ticker import PercentFormatter

    for ax, layer in zip(axes[:2], ("reply", "quote"), strict=True):
        for population, label, style, marker, color in (
            ("fixed_panel", "Fixed panel", "-", "o", BLUE),
            ("all_active_labelled", "All active labelled", "--", "s", ORANGE),
        ):
            rows = result["weekly"][population][layer]
            ax.plot([date.fromisoformat(row["start"]) for row in rows],
                    [row["cross_share"] for row in rows], style, marker=marker, ms=2, lw=1, color=color, label=label)
            for row in rows:
                if row["dyadic_ci95"] is not None:
                    ax.vlines(date.fromisoformat(row["start"]), *row["dyadic_ci95"], color=color, alpha=.36, lw=.7)
        ax.axvline(date.fromisoformat(result["windows"]["weekly_event"]["boundary"]), color=GRAY, ls=":", lw=1)
        ax.xaxis.set_major_locator(MonthLocator())
        ax.xaxis.set_major_formatter(DateFormatter("%b"))
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        ax.set(title=f"{layer.title()} weekly crossing")
    axes[0].legend(fontsize=8)
    windows = {"Event": result["event_comparison"]} | {
        date.fromisoformat(when).strftime("%d %b"): window for when, window in result["placebos"].items()
    }
    ax = axes[2]
    ax.axvline(0, color=GRAY, lw=.75)
    for y, window in enumerate(windows.values()):
        for layer, offset, color, marker in (("reply", -.12, BLUE, "o"), ("quote", .12, ORANGE, "s")):
            row = window["fixed_panel"][layer]
            _point(ax, y + offset, row["change_pp"], row["dyadic_ci95_pp"], color, marker)
    ax.set(yticks=range(len(windows)), yticklabels=list(windows),
           xlabel="Fixed-panel change (percentage points)", title="Equal windows · reply circles, quote squares")
    ax.invert_yaxis()


def _s2(axes, result):
    from matplotlib.ticker import PercentFormatter
    from .s2 import PUBLISHED_COMPARISON

    for ax, unit in zip(axes[:2], ("pairs", "events"), strict=True):
        for y, layer in enumerate(("retweet", "mention")):
            row = result["published_labels"][layer][unit]
            null = row["null"]
            _point(ax, y, row["cross_share"], None, ORANGE, "o")
            _point(ax, y + .16, null["null_mean"], null["null_interval"], BLUE, "D")
            _point(ax, y + .32, null["stub_benchmark"]["cross_share"], None, GRAY, "|")
        ax.set(yticks=[.16, 1.16], yticklabels=["Retweet", "Mention / reply"], ylim=(-.3, 1.55),
               title=f"Conover · {unit}")
    comparison = result.get("published_comparison", PUBLISHED_COMPARISON)
    for y, layer in enumerate(("retweet", "quote", "reply")):
        row = comparison[layer]
        _point(axes[2], y, row["cross_share"], None, ORANGE)
    axes[2].set(yticks=range(3), yticklabels=["Retweet", "Quote", "Reply"], title="An et al. · 2021 events",
                xlabel="Cross-side share")
    for ax in axes:
        ax.xaxis.set_major_formatter(PercentFormatter(1))
        ax.set_xlim(left=0)


SENSITIVITIES = (
    ("Common pairs", "unit.pairs"), ("Events", "unit.events"), ("Union cohort", "cohort.union"),
    ("Layer cohorts", "cohort.layer_specific"), ("No dual actions", "dual_action.without"),
    ("Broad dictionary", "dictionary.broad"), ("English sources", "language.source_and_target_english"),
    ("Evidence minimum of one", "evidence_threshold.k1"), ("Evidence minimum of five", "evidence_threshold.k5"),
    ("Looser stance cutoffs", "label_threshold.looser"), ("Tighter stance cutoffs", "label_threshold.tighter"),
    ("Without busiest accounts", "busiest_accounts.without_ten_busiest"),
    ("Without late targets", "late_targets.without_final_14_days"),
    ("Without omission accounts", "release_coverage.exclude_accounts"),
    ("Matched production labels", "label_source.production"), ("Matched human labels", "label_source.human"),
    ("Actor-balanced", "actor_weighting.actor_balanced"),
)


def _sensitivity(ax, variants):
    rows = []
    for label, path in SENSITIVITIES:
        family, variant = path.split(".")
        estimate = variants[family][variant]["estimates"]
        row = estimate["contrasts"][KEY] if estimate else {}
        interval = row.get("ci95_pp") or row.get("actor_bootstrap_pp", {}).get("interval95")
        rows.append((label, row.get("effect_pp"), interval, BLUE, "o" if family != "actor_weighting" else "s"))
    _forest(ax, rows, "Reply − repost (percentage points)")


def _fixture_inputs(read):
    from .rq2_decomposition import kitagawa

    rq1 = read("rq1_synthetic")
    ladders = rq1["same_post"]["common"]["pairwise"]
    main, quote = (ladders[key] for key in (KEY, "quote_minus_repost"))
    # The checked-in synthetic RQ2 JSON is reaction coding. Use synthetic RQ1
    # rate inputs and the production Kitagawa estimator to exercise its plot.
    estimates = []
    for step in ("actor_author_pairs", HEADLINE):
        gap = main["estimates"][step]["difference"]
        estimates.append(kitagawa([[4, 6], [6, 4]], [[1, 2 + 10 * gap], [1, 2]], ("far", "near")))
    proximity = {
        "pooled_directed_pairs": estimates[0],
        "same_post_ladder": {"estimates": {HEADLINE: estimates[1] | {
            "delta": main["estimates"][HEADLINE]["difference"], "author_bootstrap_pp": main["author_bootstrap_pp"]}}},
        "same_post_secondary_crossing": {"difference": quote["estimates"][HEADLINE]["difference"],
                                          "author_bootstrap_pp": quote["author_bootstrap_pp"]},
    }
    dry = read("dry_run_israel_palestine")["mcmc_diagnostics"]
    summary = read("null_diagnostics_synthetic")["summary"]
    nulls = {layer: {unit: {"trials": [
        summary | {"rhat": row["r_hat"], "ess": row["ess"]} for row in dry[unit][layer]]}
        for unit in ("pair", "event")} for layer in LAYERS}
    variants = {}
    for _, path in SENSITIVITIES:
        family, variant = path.split(".")
        estimates = None
        if path == "unit.pairs":
            estimates = {"contrasts": {KEY: rq1["pooled_pair_lpm"]["contrasts"][KEY]}}
        elif family in ("unit", "cohort"):
            cohort = rq1["mixing_by_cohort"][variant if family == "cohort" else "common"]
            unit = "pairs" if family == "cohort" else variant
            gap = cohort["reply"][unit]["cross_share"] - cohort["repost"][unit]["cross_share"]
            estimates = {"contrasts": {KEY: {"effect_pp": _pp(gap)}}}
        variants.setdefault(family, {})[variant] = {"estimates": estimates}
    return rq1 | {"null_references": nulls}, proximity, read("rq3_synthetic")["planted"], variants


def render(project, destination, *, topics=(), fallback=None, fixtures=False):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    def read(stem, topic=None):
        path = project / "results" / f"{stem}.json"
        if not path.is_file():
            raise RuntimeError(f"Missing results/{path.name}. Run its analysis before rendering.")
        result = read_json(path)
        if topic and (result.get("topic") != topic or result.get("synthetic", False) is not False):
            raise ValueError(f"results/{path.name} is not a real result for {topic}.")
        return result

    jobs = []
    settings = load_nulls(project).diagnostics
    for topic in (("fixtures",) if fixtures else topics):
        if fixtures:
            rq1, proximity, rq3, variants = _fixture_inputs(read)
        else:
            rq1 = read(f"rq1_{topic}", topic)
            result = read(f"rq2_decomposition_{topic}", topic)
            proximity = result["variants"][result["primary"]]
            rq3 = read(f"rq3_{topic}", topic)["low_overlap_crossing"]
            variants = read(f"sensitivity_{topic}", topic)["variants"]
        label = TOPIC_NAMES.get(topic, "Fixture data")
        jobs.extend([
            (f"rq1_{topic}", label, 1, 3.75, _rq1, (rq1, proximity), False),
            (f"rq2_decomposition_{topic}", label, 2, 3.35, _rq2, (proximity,), False),
            (f"null_diagnostics_{topic}", f"{label}\n× Uncalibrated · dashed threshold", 2, 4.15, _null,
             (rq1["null_references"], settings), False),
            (f"rq3_removal_{topic}", f"{label}\nLow-overlap crossing links retained", 2, 5.05, _retention,
             (rq3, "Low-overlap partner rank"), False),
            (f"sensitivity_{topic}", label, 1, 5.15, _sensitivity, (variants,), False),
        ])
    if fallback:
        result = read(f"follow_only_{fallback}", fallback)
        scored = result["same_post_contrasts"][KEY]
        rows = [("Matched overlap rank", _pp(scored["mean_overlap_percentile"]["difference"]), None, BLUE, "o"),
                ("Matched far share", _pp(scored["far_share"]["difference"]), None, BLUE, "o"),
                ("Pooled far share", _pp(result["reply_minus_repost_far_share"]),
                 list(map(_pp, result["dyadic_ci95"])) if result["dyadic_ci95"] is not None else None, ORANGE, "s")]
        jobs.extend([
            (f"follow_only_{fallback}", TOPIC_NAMES[fallback], 1, 2.5, _forest,
             (rows, "Reply − repost (percentage points)"), False),
            (f"rq3_removal_{fallback}", f"{TOPIC_NAMES[fallback]}\nLow-overlap links retained", 2, 5.05, _retention,
             (result["low_overlap_bridges"], "Low-overlap partner rank"), False),
        ])
    if fixtures or (topics and (project / "results/s1.json").is_file()):
        s1 = read("s1_synthetic" if fixtures else "s1")
        if fixtures or (s1.get("synthetic") is False and s1.get("topic") in topics):
            jobs.append(("s1_weekly", TOPIC_NAMES.get(s1.get("topic"), "Fixture data"), 3, 6.45, _s1, (s1,), False))
    jobs.append(("s2_benchmark", "Twitter benchmarks\nObserved ○ · matched null ◇ · analytic stub |", 3, 5.1,
                 _s2, (read("s2_twitter2010"),), True))
    destination.mkdir(parents=True, exist_ok=True)
    paths = []
    with matplotlib.rc_context(REPORT_STYLE):
        for stem, title, panels, height, draw, args, sharex in jobs:
            fig, axes = plt.subplots(panels, 1, figsize=(COLUMN_WIDTH, height), sharex=sharex, layout="constrained")
            try:
                fig.suptitle(title, weight="bold")
                draw(axes, *args)
                for name in (stem + ".pdf", stem + ".png"):
                    path = destination / name
                    save_figure(fig, path, dpi=220)
                    paths.append(path)
            finally:
                plt.close(fig)
    print(f"Rendered {len(paths) // 2} report figures to {destination}")
    return paths
