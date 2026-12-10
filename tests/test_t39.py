"""Check quote descriptions and the null contrasts figure on invented data."""

from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_t34 import TOPICS, _check_text_layout, aggregates
from wtad import cli, follow_exploratory, follow_figures
from wtad.pass1_state import write_json
from wtad.results_manifest import write_manifest
from wtad.rq1 import LAYERS, Interaction


@pytest.fixture
def quote_reactions():
    edges = {layer: [] for layer in LAYERS}
    scores = {}
    for post, author, quotes, reposts, replies in (
        (1, 80, [(1, .9), (1, .9)], [(2, .1)], [(9, .7)]),
        (2, 80, [(3, .7), (4, .5)], [(4, .5), (5, .3)], [(10, .4)]),
        (3, 81, [(actor, .2) for actor in range(11, 16)], [(16, .6)], [(17, .8)]),
        (4, 81, [(actor, .1) for actor in range(18, 39)], [(18, .1)], [(39, None)]),
        (5, 80, [(40, None)], [(2, .1)], [(9, .7)]),
    ):
        for layer, reactions in (("quote", quotes), ("repost", reposts), ("reply", replies)):
            for actor, percentile in reactions:
                edges[layer].append(Interaction(actor, author, layer, post))
                stratum = None if percentile is None else "far" if percentile <= .5 else "near"
                scores[actor, author] = (stratum, percentile)
    following = {4: [80], 11: [81], 80: [2], 81: [12, 16, 18]}
    users = sorted(following)
    index = SimpleNamespace(users=np.array(users), outgoing=lambda i: np.array(following[users[i]]))
    return edges, scores, index


def test_quote_descriptions_and_three_reactions_by_hand(quote_reactions, monkeypatch):
    edges, scores, index = quote_reactions
    published = {"primary": {"estimate": 35, "posts": 4, "authors": 2},
                 "secondary": {"quote_minus_repost": {"estimate": 15, "posts": 4, "authors": 2}}}
    three_draws = []
    bootstrap = follow_exploratory._bootstrap_samples

    def track_samples(totals, stream):
        draws = bootstrap(totals, stream)
        if draws.shape[1] == 3:
            three_draws.append(draws)
        return draws

    monkeypatch.setattr(follow_exploratory, "_bootstrap_samples", track_samples)
    result = follow_exploratory._rq1(TOPICS[0], edges, scores, published, index)
    quote = result["rq1_quote_minus_repost"]
    assert quote["bootstrap_seed"] == 20261210
    assert quote["equal_post_weights"]["estimate"] == pytest.approx(15)
    for band, gap in zip(("2", "3-5", "6-20", "more_than_20"), (80, 20, -40, 0), strict=True):
        row = quote["by_scored_reactors"][band]
        assert (row["posts"], row["authors"]) == (1, 1)
        assert row["estimate"] == pytest.approx(gap)
        assert row["author_bootstrap_pp"]["interval95"] == pytest.approx([gap, gap])
    fixed = 100 * (.5 * .8 + .2 - (5 / 6) * .4) / (.5 + 1 + 5 / 6 + 21 / 22)
    fixed_author_2 = -100 * (5 / 6) * .4 / (5 / 6 + 21 / 22)
    direct_author_2 = 50 * (-.6 - 20 / 21)
    for key, expected, posts, interval in (
        ("post_fixed_effect", fixed, 4, [fixed_author_2, 40]),
        ("direct_link_same_post", (direct_author_2 - 50) / 2, 4, [direct_author_2, -50]),
        ("linked_pairs_only", -40 / 3, 3, [-20, 0]),
        ("exclusive_reactors", 80 / 3, 3, [-40, 60]),
    ):
        row = quote[key]
        assert row["estimate"] == pytest.approx(expected)
        assert (row["posts"], row["authors"]) == (posts, 2)
        assert row["author_bootstrap_pp"]["defined_draws"] == 999
        assert row["author_bootstrap_pp"]["interval95"] == pytest.approx(interval)
    assert quote["direct_link_same_post"]["layer_means"] == pytest.approx({
        "quote": 25 * (.5 + .4 + 1 / 21), "repost": 25 * (1 + .5 + 1 + 1),
    })
    pooled = quote["equal_reactor_weights"]
    assert pooled["scored_reactors"] == {"quote": 29, "repost": 5}
    assert pooled["estimate"] == pytest.approx(100 * (5.2 / 29 - 1.6 / 5))
    assert pooled["author_bootstrap_pp"]["interval95"] == pytest.approx([100 * (3.1 / 26 - .7 / 2), 40])

    three = result["rq1_three_reactions"]
    assert three["bootstrap_seed"] == 20261210
    assert (three["posts"], three["authors"]) == (3, 2)
    assert three["layer_means"] == pytest.approx({"reply": 190 / 3, "repost": 110 / 3, "quote": 170 / 3})
    samples, = three_draws
    for name, estimate, interval in (
        ("reply_minus_repost", 80 / 3, [20, 30]),
        ("quote_minus_repost", 20, [-40, 50]),
        ("reply_minus_quote", 20 / 3, [-20, 60]),
    ):
        row = three["contrasts"][name]
        assert row["estimate"] == pytest.approx(estimate)
        boot = row["author_bootstrap_pp"]
        assert boot["draws"] == boot["defined_draws"] == len(samples) == 999
        assert boot["interval95"] == pytest.approx(interval)
        left, right = name.split("_minus_")
        gaps = 100 * (samples[:, LAYERS.index(left)] - samples[:, LAYERS.index(right)])
        assert boot["median"] == pytest.approx(np.median(gaps))


def test_reposter_bands_by_hand():
    def post(replies, reposts):
        return {"reply": replies, "repost": reposts}

    posts = {1: post([.6], [.2]), 2: post([.4, .8], [.5] * 3), 3: post([.1], [.3, .5]), 4: post([.9], [.4] * 31)}
    rows = follow_exploratory._by_reposters(posts, lambda value: value)
    assert [row["scored_reposters"] for row in rows] == ["1", "2-3", "4-10", "11-30", "more_than_30"]
    assert [(row["posts"], row["replies"], row["reposts"]) for row in rows] == [
        (1, 1, 1), (2, 3, 5), (0, 0, 0), (0, 0, 0), (1, 1, 31)]
    assert [row["reply_mean"] for row in rows] == pytest.approx([60, 35, None, None, 90])
    assert [row["repost_mean"] for row in rows] == pytest.approx([20, 45, None, None, 40])


def test_null_contrast_figure_artists_and_layout(aggregates, monkeypatch):
    keys = ("tier_a", "quote_minus_repost", "reply_minus_quote", "tier_b")
    sources = {}
    for i, topic in enumerate(TOPICS):
        contrasts = {
            key: dict(posts=11984 - 1200 * j, observed_gap=value - i, null_mean=mean,
                      null_interval_95=[mean - .8, mean + .6], tail_probability=p, validated=validated)
            for j, (key, value, mean, p, validated) in enumerate(zip(
                keys, (-.84, -1.83, 1.16, -1.6), (-1, -.32, .31, -.5), (.6763, .003, .456, .05),
                (True, True, False, True), strict=True
            ))
        }
        write_json(aggregates / "results" / f"follow_null_exploratory_{topic}.json", {"contrasts": contrasts})
        sources[topic] = contrasts

    save = follow_figures.save_figure
    inspected = []

    def inspect(fig, path, *, dpi):
        if path.name.startswith("follow_rq1_null_contrasts_") and path.suffix == ".png":
            topic = next(topic for topic in TOPICS if topic in path.stem)
            rows = [sources[topic][key] for key in keys]
            ax, = fig.axes
            zero, *markers = ax.lines
            assert list(zero.get_xdata()) == [0, 0]
            for y, row in enumerate(rows):
                diamond, circle = markers[2 * y:2 * y + 2]
                assert diamond.get_marker() == "D" and diamond.get_color() == follow_figures.GRAY
                assert circle.get_marker() == "o" and circle.get_markerfacecolor() == follow_figures.BLUE
                assert diamond.get_markersize() < circle.get_markersize()
                assert [diamond.get_xdata()[0], circle.get_xdata()[0]] == [row["null_mean"], row["observed_gap"]]
                assert [diamond.get_ydata()[0], circle.get_ydata()[0]] == [y, y]
                bar = ax.patches[y]
                assert (bar.get_x(), bar.get_x() + bar.get_width()) == pytest.approx(row["null_interval_95"])
                assert bar.get_y() + bar.get_height() / 2 == pytest.approx(y)
                label = follow_figures._number(row["observed_gap"])
                assert any(t.get_text() == label and abs(t.get_position()[1] - y) < .2 for t in ax.texts)
            assert ax.texts[0].get_weight() == "bold"
            labels = [t.get_text() for t in ax.texts]
            assert [label for label in labels if label.startswith(("Reply", "Quote"))] == [
                "Reply minus repost", "Quote minus repost", "Reply minus quote", "Reply minus repost, no direct follow",
            ]
            assert [label for label in labels if "posts" in label] == [
                "11,984 posts, main comparison", "10,784 posts", "9,584 posts", "8,384 posts",
            ]
            assert [label for label in labels if label.startswith("p ")] == ["p = 0.68", "p < 0.01", "p = 0.05"]
            assert fig.texts[-1].get_text() == "Grey bands hold 95% of 1,000 random follow networks."
            _check_text_layout(fig)
            inspected.append(path.name)
        save(fig, path, dpi=dpi)

    monkeypatch.setattr(cli, "PROJECT_ROOT", aggregates)
    monkeypatch.setattr(follow_figures, "save_figure", inspect)
    assert cli.main(["follow-figures"]) == 0
    destination = aggregates / "figures"
    for topic in TOPICS:
        stem = f"follow_rq1_null_contrasts_{topic}"
        assert all((destination / f"{stem}{suffix}").is_file() for suffix in (".pdf", ".png", "_slide.png"))
    assert len(inspected) == 4
    entries = write_manifest(aggregates)
    for name, results in (("rq1", ("only", "null", "exploratory")), ("rq1_null_contrasts", ("null_exploratory",))):
        entry = entries[f"figures/follow_{name}_{TOPICS[0]}_slide.png"]
        assert set(entry["figure_inputs"]) == {f"results/follow_{result}_{TOPICS[0]}.json" for result in results}
