"""Render the follow-only exhibits from published aggregates."""

from functools import partial
from math import isnan, nan

from .figure_output import save_figure
from .pass1_state import read_json
from .report_figures import BLUE, COLUMN_WIDTH, GRAY, ORANGE, PURPLE, REPORT_STYLE, TOPIC_NAMES


STRATEGIES = (
    ("targeted_retained_share", "Most low-overlap partners", ORANGE, "o", "-", "//"),
    ("high_degree_retained_share", "Most connected", BLUE, "s", "--", ".."),
    ("matched_random", "Random accounts", PURPLE, "D", ":", ""),
)


def _interval(row):
    return (row.get("author_bootstrap_pp") or {}).get("interval95")


def _number(value):
    return f"{value:.2f}".replace("-", "−")


def _row_text(ax, x, y, text, **kwargs):
    from matplotlib.transforms import blended_transform_factory

    transform = blended_transform_factory(ax.figure.transFigure, ax.transData)
    ax.text(x, y, text, transform=transform, va="center", **kwargs)


def _forest_axis(ax, count, xlabel):
    ax.axvline(0, color=GRAY, lw=.65, zorder=0)
    ax.set(ylim=(count - .45, -.55), yticks=[], xlabel=xlabel)
    ax.spines["left"].set_visible(False)
    ax.use_sticky_edges = False
    ax.margins(x=.10)


def _estimate(ax, y, value, interval, *, color, marker, filled=True, band=False, size=6):
    if interval is not None:
        if band:
            ax.barh(y, interval[1] - interval[0], left=interval[0], height=.24, color=".86", zorder=1)
        else:
            ax.hlines(y, *interval, color=color, lw=1.4, zorder=2)
    if value is not None:
        ax.plot(value, y, marker=marker, ls="none", color=color,
                mfc=color if filled else "white", mew=1.3, ms=size, zorder=3)


def _rq1(fig, primary, pooled, null, *, slide):
    fig.subplots_adjust(left=.35 if slide else .32, right=.74, bottom=.31, top=.94 if slide else .86)
    ax = fig.subplots()
    reactions = sum(pooled["scored_reactors"].values())
    rows = (
        ("All posts pooled", f"{reactions:,} reactions on shared posts", pooled["estimate"], _interval(pooled)),
        ("Same post (main)", f"{primary['posts']:,} posts", primary["estimate"], _interval(primary)),
        ("Same post, random\nfollow network", f"{null['tier_a_posts']:,} posts", null["null_mean"],
         null.get("null_interval_95")),
    )
    _forest_axis(ax, len(rows), "Reply minus repost gap (percentile points)")
    for y, (label, support, value, interval) in enumerate(rows):
        weight = "bold" if y == 1 else "normal"
        _row_text(ax, .035, y - .12, label, weight=weight)
        _row_text(ax, .035, y + (.29 if y == 2 else .18), support, color=GRAY)
        _estimate(ax, y, value, interval, color=GRAY if y == 2 else BLUE,
                  marker=("o", "o", "D")[y], filled=y != 0, band=y == 2)
        label = _number(value) if value is not None else "Unavailable"
        if interval is not None:
            label += f"  [{_number(interval[0])}, {_number(interval[1])}]"
        _row_text(ax, .975, y, label, ha="right", weight=weight)
    fig.text(.035, .16, "← Repliers less similar to the author", va="center")
    fig.text(.975, .16, "Repliers more similar to the author →", ha="right", va="center")
    observed = null["observed_gap"]
    if observed is not None:
        fig.text(.035, .06, f"Random networks rank cohort pairs only. On that scale the real gap is {_number(observed)}.",
                 color=GRAY)


def _null_contrasts(fig, contrasts, *, slide):
    fig.subplots_adjust(left=.45 if slide else .40, right=.80, bottom=.26, top=.94 if slide else .86)
    ax = fig.subplots()
    rows = (
        ("tier_a", "Reply minus repost"),
        ("quote_minus_repost", "Quote minus repost"),
        ("reply_minus_quote", "Reply minus quote"),
        ("tier_b", "Reply minus repost, no direct follow"),
    )
    _forest_axis(ax, len(rows), "Gap (percentile points)")
    for y, (key, label) in enumerate(rows):
        row = contrasts[key]
        weight = "bold" if key == "tier_a" else "normal"
        support = f"{row['posts']:,} posts" + (", main comparison" if key == "tier_a" else "")
        _row_text(ax, .035, y - .14, label, weight=weight)
        _row_text(ax, .035, y + .16, support, color=GRAY)
        _estimate(ax, y, row["null_mean"], row["null_interval_95"], color=GRAY, marker="D", band=True, size=4)
        observed = row["observed_gap"]
        _estimate(ax, y, observed, None, color=BLUE, marker="o")
        probability = row["tail_probability"] if row["validated"] else None
        value = _number(observed) if observed is not None else "Unavailable"
        _row_text(ax, .975, y - .14 if probability is not None else y, value, ha="right", weight=weight)
        if probability is not None:
            label = "p < 0.01" if probability < .01 else f"p = {probability:.2f}"
            _row_text(ax, .975, y + .16, label, ha="right", color=GRAY)
    fig.text(.035, .07, "Grey bands hold 95% of 1,000 random follow networks.", color=GRAY)


def _null(fig, result, *, slide):
    from matplotlib.ticker import MaxNLocator

    fig.subplots_adjust(left=.10, right=.96, bottom=.17, top=.84 if slide else .77)
    ax = fig.subplots()
    gaps = [draw["gap"] for chain in result["chains"] for draw in chain["draws"] if draw["gap"] is not None]
    heights, _, _ = ax.hist(gaps, bins="auto", color=BLUE, edgecolor="white", linewidth=.6)
    validated = result.get("validated", False)
    label = f"{len(gaps):,} random follow networks, same degrees"
    if not validated:
        label = f"Technical check\n{label}"
    ax.text(0, 1.035, label, transform=ax.transAxes)
    interval = result.get("null_interval_95")
    if interval is not None:
        ax.axvspan(*interval, color=".90", zorder=0)
        ax.text(1, 1.035, "Shading shows central 95%", ha="right", transform=ax.transAxes, color=GRAY)
    ax.set(ylim=(0, max(heights.max(), 1) * 1.38), ylabel="Networks",
           xlabel="Reply minus repost gap (percentile points)")
    ax.margins(x=.075)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True, nbins=5))
    observed = result["observed_gap"]
    probability = result.get("tail_probability")
    if observed is not None:
        ax.axvline(observed, color=ORANGE, ls="--", lw=1.45)
        left, right = ax.get_xlim()
        align = "right" if observed > (left + right) / 2 else "left"
        text = "Real network"
        if validated and probability is not None:
            text += f"\np = {_number(probability)}"
        ax.annotate(text, (observed, .95), xycoords=ax.get_xaxis_transform(),
                    xytext=(-7 if align == "right" else 7, 0), textcoords="offset points",
                    ha=align, va="top", color=ORANGE)


def _retained(rows, key):
    values = [row[key]["mean"] if key == "matched_random" else row[key] for row in rows]
    return [1, *values]


def _curve_labels(ax, x, endpoints):
    floor = .035
    spacing = .25
    for index, (value, label, color) in enumerate(sorted(endpoints)):
        limit = .98 - (len(endpoints) - index - 1) * spacing
        label_y = max(floor, min(value, limit))
        ax.annotate(label, (x, value), xytext=(x + .75, label_y), color=color, va="center",
                    annotation_clip=False, arrowprops={"arrowstyle": "-", "color": color, "lw": .7,
                                                       "relpos": (0, .5)})
        floor = label_y + spacing


def _retention(ax, orders):
    from matplotlib.ticker import PercentFormatter

    first, second = (order["removal_curve"] for order in orders)
    x = [0, *(row["removed_percent"] for row in first)]
    x_second = [0, *(row["removed_percent"] for row in second)]
    endpoints = []
    for key, label, color, marker, style, _ in STRATEGIES:
        values = _retained(first, key)
        ax.plot(x, values, color=color, marker=marker, ls=style, lw=1.5, ms=6)
        ax.plot(x_second, _retained(second, key), color=color, marker=marker, ls="none",
                mfc="white", mew=1.0, ms=3.6, zorder=3)
        if values[-1] is not None:
            endpoints.append((values[-1], label.replace(" partners", "\npartners"), color))
    ax.set(xlabel="Accounts removed (%)", ylabel="Low-overlap links retained", xticks=x,
           xlim=(-.4, x[-1] + .5), ylim=(0, 1.06))
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.text(0, 1.025, "Lines show the first fold order\nHollow markers show the second",
            transform=ax.transAxes, va="bottom")
    _curve_labels(ax, x[-1], endpoints)


def _loss(ax, order):
    from matplotlib.ticker import PercentFormatter

    top = next(row for row in order["removal_curve"] if row["removed_percent"] == 1)
    for index, (key, label, color, _, _, hatch) in enumerate(STRATEGIES[:2]):
        retained = [top[group][key] for group in ("low_overlap", "high_overlap")]
        lost = [1 - value if value is not None else nan for value in retained]
        center = index * .48 - .24
        bars = ax.bar([center, center + 1], lost, width=.34, color=color, edgecolor="white",
                      hatch=hatch, label=label.replace(" partners", "\npartners"))
        ax.bar_label(bars, labels=["" if isnan(value) else f"{value:.1%}" for value in lost], padding=4)
    ax.set(xticks=[0, 1], xticklabels=["Low-overlap\nlinks", "High-overlap\nlinks"],
           xlabel=f"Remove the top {top['removed_percent']}%\nExploratory", ylabel="Held-out links lost")
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.margins(y=.23)
    ax.set_ylim(bottom=0)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.025), frameon=False, borderaxespad=0,
              handlelength=1.4, handletextpad=.5)


def _rq2(fig, result, exploratory, *, slide):
    bottom, top = (.36, .78) if slide else (.26, .80)
    left = fig.add_axes((.11, bottom, .285 if slide else .305, top - bottom))
    right = fig.add_axes((.69, bottom, .29, top - bottom))
    orders = result["low_overlap_bridges"]["fold_orders"]
    _retention(left, orders)
    _loss(right, exploratory["fold_orders"][0])
    if all(row["matched_random"].get("final_target_cells") == 1 for order in orders for row in order["removal_curve"]):
        fig.text(.035, .045, "The random accounts could not be matched on degree.", color=GRAY)


def _checks(fig, rq1, *, slide):
    secondary, robustness = rq1["secondary"], rq1["robustness"]
    alternatives = robustness["alternative_far_shares"]
    panels = (
        ("Overlap gap (percentile points)", (
            ("Main comparison", rq1["primary"]),
            ("No direct follow link", rq1["tier_b"]),
            ("Main comparison on those posts", rq1["tier_a_on_tier_b_posts"]),
            ("Quote minus repost", secondary["quote_minus_repost"]),
            ("Reply minus quote", secondary["reply_minus_quote"]),
            ("All retained accounts", robustness["all_retained"]),
            ("Last 61 days", robustness["snapshot_window"]),
            ("Replied or reposted only", robustness["exclusive_reactors"]),
        )),
        ("Far-share gap (percentage points)", (
            ("Far share", secondary["far_share_difference"]),
            ("Adamic–Adar", alternatives["adamic_adar_median"]["far_share_difference"]),
            ("Size-matched Jaccard", alternatives["jaccard_matched_median"]["far_share_difference"]),
            ("Without most-followed accounts", alternatives["trimmed_overlap_median"]["far_share_difference"]),
        )),
    )
    fig.subplots_adjust(left=.37, right=.85, top=.87, bottom=.09, hspace=.48)
    axes = fig.subplots(2, 1, height_ratios=[2, 1])
    for ax, (xlabel, rows) in zip(axes, panels, strict=True):
        _forest_axis(ax, len(rows), xlabel)
        _row_text(ax, .965, -.75, "Posts", ha="right", color=GRAY)
        for y, (label, row) in enumerate(rows):
            weight = "bold" if label == "Main comparison" else "normal"
            _row_text(ax, .035, y, label, weight=weight)
            _row_text(ax, .965, y, f"{row['posts']:,}", ha="right", weight=weight)
            _estimate(ax, y, row["estimate"], _interval(row), color=BLUE,
                      marker="s" if label == "Main comparison" else "o", filled=label == "Main comparison")
            if row["estimate"] is None:
                ax.text(.05, y, "Unavailable", transform=ax.get_yaxis_transform(), va="center", color=GRAY)


def render(project, destination):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    jobs = []
    for topic, title in TOPIC_NAMES.items():
        only, null, exploratory = (read_json(project / "results" / f"follow_{stem}_{topic}.json")
                                   for stem in ("only", "null", "exploratory"))
        jobs.extend([
            (f"follow_rq1_{topic}", f"{title}\nFollow overlap by reaction", 4.1,
             partial(_rq1, primary=only["rq1"]["primary"], pooled=exploratory["rq1"]["equal_reactor_weights"], null=null)),
            (f"follow_null_{topic}", f"{title}\nRandom follow networks", 3.9, partial(_null, result=null)),
            (f"follow_rq2_{topic}", f"{title}\nHeld-out links after account removal", 5.4,
             partial(_rq2, result=only["rq2"], exploratory=exploratory["rq2"])),
            (f"follow_rq1_checks_{topic}", f"{title}\nSame-post checks for reply minus repost unless specified", 7.2,
             partial(_checks, rq1=only["rq1"])),
        ])
        source = project / "results" / f"follow_null_exploratory_{topic}.json"
        if source.is_file():
            jobs.append((f"follow_rq1_null_contrasts_{topic}", f"{title}\nObserved gaps and random follow networks",
                         4.5, partial(_null_contrasts, contrasts=read_json(source)["contrasts"])))

    destination.mkdir(parents=True, exist_ok=True)
    paths = []
    for stem, title, height, draw in jobs:
        for slide in (False, True) if not stem.startswith("follow_rq1_checks_") else (False,):
            size = 18 if slide else 9
            style = REPORT_STYLE | dict.fromkeys(
                ("font.size", "axes.labelsize", "axes.titlesize", "xtick.labelsize", "ytick.labelsize",
                 "figure.titlesize", "legend.fontsize"), size
            ) | {"axes.grid": False, "axes.unicode_minus": True, "axes.facecolor": "white",
                 "figure.facecolor": "white", "savefig.facecolor": "white", "savefig.bbox": None,
                 "savefig.transparent": False}
            with matplotlib.rc_context(style):
                fig = plt.figure(figsize=(12, 6) if slide else (2 * COLUMN_WIDTH, height))
                try:
                    if not slide:
                        fig.suptitle(title, x=.035, y=.975, ha="left", weight="bold")
                    draw(fig, slide=slide)
                    dpi = 200 if slide else 220
                    for suffix in ("_slide.png",) if slide else (".pdf", ".png"):
                        path = destination / (stem + suffix)
                        save_figure(fig, path, dpi=dpi)
                        paths.append(path)
                finally:
                    plt.close(fig)
    return paths
