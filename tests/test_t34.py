"""Check the follow figures using invented aggregate results."""

import json
from itertools import combinations

from matplotlib.text import Text
import numpy as np
from PIL import Image
import pytest

from wtad import cli, follow_figures


TOPICS = ("israel_palestine", "russia_ukraine")


@pytest.fixture
def aggregates(tmp_path):
    def estimate(value, posts):
        return {"estimate": value, "posts": posts, "author_bootstrap_pp": {"interval95": [value - 1, value + 2]}}

    destination = tmp_path / "results"
    destination.mkdir()
    for index, topic in enumerate(TOPICS):
        rq1 = {
            "primary": estimate(-1.25 - index, 1234), "tier_b": estimate(-3, 500),
            "tier_a_on_tier_b_posts": estimate(-4, 500),
            "secondary": {"quote_minus_repost": estimate(2, 300), "reply_minus_quote": estimate(-5, 400),
                          "far_share_difference": estimate(3, 1234)},
            "robustness": {
                "all_retained": estimate(-2, 1500), "snapshot_window": estimate(-.5, 310),
                "exclusive_reactors": {"estimate": -.25, "posts": 1000},
                "alternative_far_shares": {key: {"far_share_difference": estimate(value, posts)}
                                           for key, value, posts in [("adamic_adar_median", 5, 1200),
                                                                     ("jaccard_matched_median", 2, 1190),
                                                                     ("trimmed_overlap_median", 1, 900)]},
            },
        }
        null = {
            "observed_gap": -1.8 - index, "null_mean": -.8, "tier_a_posts": 1234,
            "null_interval_95": [-2.1, 1.7] if index == 0 else None,
            "chains": [{"draws": [{"gap": value} for value in (-2.1, -.7, -.7, -.5, 1.7)]}],
            "validated": index == 0, "tail_probability": .6763,
        }
        orders, extra_orders = [], []
        for offset in (0, .03):
            rows, extra_rows = [], []
            for budget, low, degree, random in [(1, .70, .74, .97), (2, .61, .65, .94),
                                                (5, .44, .46, .90), (10, .26, .27, .81)]:
                row = {"targeted_retained_share": low + offset, "high_degree_retained_share": degree + offset}
                rows.append({"removed_percent": budget, **row, "matched_random": {"mean": random + offset / 2,
                                                                                   "final_target_cells": 1}})
                extra_rows.append({"removed_percent": budget, "low_overlap": {key: value + .015 for key, value in row.items()},
                                   "high_overlap": {"targeted_retained_share": .84 + offset,
                                                    "high_degree_retained_share": .79 + offset}})
            orders.append({"removal_curve": rows})
            extra_orders.append({"removal_curve": extra_rows})
        pooled = estimate(3.5 + index, 1234) | {"scored_reactors": {"reply": 1345, "repost": 2432}}
        if index:
            pooled["author_bootstrap_pp"] = None
        for stem, result in (
            ("only", {"rq1": rq1, "rq2": {"low_overlap_bridges": {"fold_orders": orders}}}),
            ("null", null),
            ("exploratory", {"rq1": {"equal_reactor_weights": pooled}, "rq2": {"fold_orders": extra_orders}}),
        ):
            (destination / f"follow_{stem}_{topic}.json").write_text(json.dumps(result), encoding="utf-8")
    return tmp_path


def _check_rq1(ax, only, pooled, null):
    primary = only["rq1"]["primary"]
    assert [line.get_xdata()[0] for line in ax.lines[1:]] == [pooled["estimate"], primary["estimate"], null["null_mean"]]
    assert [line.get_ydata()[0] for line in ax.lines[1:]] == [0, 1, 2]
    assert ax.lines[1].get_markerfacecolor() == "white"
    assert ax.lines[2].get_markerfacecolor() == ax.lines[2].get_color()
    intervals = [row["author_bootstrap_pp"]["interval95"] for row in (pooled, primary) if row["author_bootstrap_pp"]]
    assert [list(artist.get_segments()[0][:, 0]) for artist in ax.collections] == intervals
    if null["null_interval_95"]:
        bar, = ax.patches
        assert (bar.get_x(), bar.get_x() + bar.get_width()) == pytest.approx(null["null_interval_95"])
    else:
        assert not ax.patches
    labels = {t.get_text() for t in ax.texts}
    assert {"3,777 reactions on shared posts", "1,234 posts"} <= labels
    if null["validated"]:
        assert "−1.25  [−2.25, 0.75]" in labels


def _check_null(ax, null):
    gaps = [draw["gap"] for chain in null["chains"] for draw in chain["draws"]]
    assert list(ax.lines[0].get_xdata()) == [null["observed_gap"]] * 2
    assert len(ax.containers) == 1
    bars = ax.containers[0].patches
    heights, edges = np.histogram(gaps, bins="auto")
    np.testing.assert_allclose([bar.get_x() for bar in bars], edges[:-1])
    np.testing.assert_array_equal([bar.get_height() for bar in bars], heights)
    if null["null_interval_95"]:
        band = ax.patches[-1]
        assert (band.get_x(), band.get_x() + band.get_width()) == pytest.approx(null["null_interval_95"])
    text = "\n".join(t.get_text() for t in ax.texts)
    assert "5 random follow networks, same degrees" in text
    if null["validated"]:
        assert f"p = {null['tail_probability']:.2f}" in text
    else:
        assert "Technical check" in text and "p =" not in text


def _check_rq2(axes, only, exploratory):
    left, right = axes
    orders = only["rq2"]["low_overlap_bridges"]["fold_orders"]
    for index, key in enumerate(("targeted_retained_share", "high_degree_retained_share", "matched_random")):
        for fold, order in enumerate(orders):
            line = left.lines[2 * index + fold]
            rows = order["removal_curve"]
            assert list(line.get_xdata()) == [0, *(row["removed_percent"] for row in rows)]
            assert list(line.get_ydata()) == [1, *(row[key]["mean"] if isinstance(row[key], dict) else row[key] for row in rows)]
            assert (line.get_linestyle() == "None") == bool(fold)
            if fold:
                assert line.get_markerfacecolor() == "white"
                assert line.get_markersize() < left.lines[2 * index].get_markersize()
    top = exploratory["rq2"]["fold_orders"][0]["removal_curve"][0]
    for bars, key in zip(right.containers, ("targeted_retained_share", "high_degree_retained_share"), strict=True):
        assert [bar.get_height() for bar in bars] == pytest.approx([1 - top[group][key] for group in ("low_overlap", "high_overlap")])
    labels = {t.get_text() for t in right.texts}
    assert labels == {f"{1 - value:.1%}" for group in ("low_overlap", "high_overlap") for value in top[group].values()}


def _check_forests(axes, rq1):
    secondary, robust = rq1["secondary"], rq1["robustness"]
    rows = (
        [rq1[key] for key in ("primary", "tier_b", "tier_a_on_tier_b_posts")]
        + [secondary[key] for key in ("quote_minus_repost", "reply_minus_quote")]
        + [robust[key] for key in ("all_retained", "snapshot_window", "exclusive_reactors")],
        [secondary["far_share_difference"]]
        + [entry["far_share_difference"] for entry in robust["alternative_far_shares"].values()],
    )
    for ax, expected in zip(axes, rows, strict=True):
        assert [line.get_xdata()[0] for line in ax.lines[1:]] == [row["estimate"] for row in expected]
        assert [t.get_text() for t in ax.texts[2::2]] == [f"{row['posts']:,}" for row in expected]
        assert [list(item.get_segments()[0][:, 0]) for item in ax.collections] == [
            row["author_bootstrap_pp"]["interval95"] for row in expected if "author_bootstrap_pp" in row]
    assert axes[0].texts[1].get_weight() == "bold"


def _check_text_layout(fig):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    labels = list(fig.texts)
    for ax in fig.axes:
        labels.extend([*ax.texts, ax.xaxis.label, ax.yaxis.label])
        for axis, limits in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
            labels.extend(tick.label1 for tick in axis.get_major_ticks() if min(limits) <= tick.get_loc() <= max(limits))
        if ax.get_legend():
            labels.extend(ax.get_legend().get_texts())
    boxes = [(label.get_text(), Text.get_window_extent(label, renderer)) for label in labels if label.get_text()]
    for label, box in boxes:
        assert fig.bbox.contains(*box.p0) and fig.bbox.contains(*box.p1), label
    for (first, a), (second, b) in combinations(boxes, 2):
        assert not a.overlaps(b), (first, second)


def test_follow_figures_cli_artists_and_reproducibility(aggregates, monkeypatch):
    save = follow_figures.save_figure
    inspected = []
    monkeypatch.setattr(cli, "PROJECT_ROOT", aggregates)

    def inspect(fig, path, *, dpi):
        if path.suffix == ".png":
            slide = path.stem.endswith("_slide")
            topic = next(value for value in TOPICS if value in path.stem)
            only, null, exploratory = (json.loads((aggregates / "results" / f"follow_{stem}_{topic}.json").read_bytes())
                                       for stem in ("only", "null", "exploratory"))
            if path.name.startswith("follow_rq1_checks_"):
                assert not slide
                _check_forests(fig.axes, only["rq1"])
            elif path.name.startswith("follow_rq1_"):
                _check_rq1(fig.axes[0], only, exploratory["rq1"]["equal_reactor_weights"], null)
            elif path.name.startswith("follow_null_"):
                _check_null(fig.axes[0], null)
            else:
                _check_rq2(fig.axes, only, exploratory)
            _check_text_layout(fig)
            assert bool(fig.get_suptitle()) is not slide
            assert fig.get_size_inches() == pytest.approx([12, 6] if slide else [7.1, fig.get_figheight()])
            assert all("_" not in t.get_text() for t in fig.findobj(Text))
            assert all(t.get_fontsize() >= (18 if slide else 9) for t in fig.findobj(Text) if t.get_text())
            assert all(not ax.spines[edge].get_visible() for ax in fig.axes for edge in ("top", "right"))
            assert all(not line.get_visible() for ax in fig.axes for line in ax.get_xgridlines() + ax.get_ygridlines())
            inspected.append(path)
        save(fig, path, dpi=dpi)

    monkeypatch.setattr(follow_figures, "save_figure", inspect)
    assert cli.main(["follow-figures"]) == 0
    assert len(inspected) == 14
    for path in inspected:
        with Image.open(path) as image:
            assert image.getpixel((0, 0))[:3] == (255, 255, 255)
            if path.stem.endswith("_slide"):
                assert image.size == (2400, 1200)
                assert image.info["dpi"] == pytest.approx((200, 200), abs=.01)
    monkeypatch.setattr(follow_figures, "save_figure", save)
    second = aggregates / "alternate-figures"
    assert cli.main(["follow-figures", "--output-dir", str(second)]) == 0
    first = aggregates / "figures"
    assert len(list(first.iterdir())) == 22
    assert not list(first.glob("follow_rq1_null_contrasts_*"))
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {p.name: p.read_bytes() for p in second.iterdir()}
