import gzip
from math import log1p

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from scripts import rq1_plain_overlap as t53
from wtad import follow_only, proximity
from wtad.config import DataPaths
from wtad.follow_index import FollowIndex, build_index, private_directory
from wtad.pass1_state import read_json, write_json
from wtad.rq1 import CONTRASTS, cohort_variants, induce


A, B, R, S, T, X, U = range(810_000_001, 810_000_008)
POSTS = range(9_900_000_001, 9_900_000_006)
PRIVATE_STRINGS = ("did:plc:t53synthetic", "t53synthetic.example", "at://t53synthetic/post", "T53 private fixture text")


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    project = tmp_path / "project"
    paths = DataPaths(tmp_path / "private")
    monkeypatch.setenv("WTAD_DATA_ROOT", str(paths.root))
    monkeypatch.setattr(proximity, "MIN_BIN_PAIRS", 2)
    (project / "config").mkdir(parents=True)
    (project / "config/pass2.toml").write_text("primary_threshold = 3\n", encoding="utf-8")
    paths.raw.mkdir(parents=True)
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        for follower, followees in {A: [R, 101, 102], B: [103], R: [A, 101, 102], S: [101],
                                    T: [102, 103], X: [A], U: [101]}.items():
            stream.writelines(f"{follower},{followee}\n" for followee in followees)
    build_index(paths, project)

    events = []
    for post, (author, replies, reposts, quotes) in zip(POSTS, (
        (A, [R, S, S, X, U], [T], [S]),
        (B, [T], [R, S], [R]),
        (B, [], [], [T, X]),
        (A, [], [X], []),
        (A, [S], [R], []),
    ), strict=True):
        for layer, actors in (("reply", replies), ("repost", reposts), ("quote", quotes)):
            for actor in actors:
                events.append({"actor": actor, "target_author": author, "target_post_id": post, "layer": layer,
                               **dict(zip(("did", "handle", "uri", "text"), PRIVATE_STRINGS, strict=True))})
    directory = paths.derived / "pass2"
    directory.mkdir(parents=True)
    interfaces = {}
    for topic in t53.ROLES:
        interactions = directory / f"interactions_{topic}.parquet"
        users = directory / f"users_{topic}.parquet"
        pq.write_table(pa.Table.from_pylist(events), interactions)
        pq.write_table(pa.table({"user": [A, B], "evidence_posts": [3, 3]}), users)
        interfaces.update({path.name: path.stat().st_size for path in (interactions, users)})
    write_json(directory / "pass2_manifest.json", {
        "scope": "full", "source_directory": "pass1", "primary_k": 3, "pass1_reuse_key": "fixture",
        "private_output_bytes": {"interfaces": interfaces},
    })

    published = {}
    headline = {}
    index = FollowIndex(private_directory(paths, project) / "index")
    for topic in t53.ROLES:
        proximity.run_proximity(paths, topic, project)
        _, edges, scores, _ = follow_only._load_inputs(paths, topic, project)
        authors, scored = follow_only._scored_posts(induce(edges, cohort_variants(edges)["common"]), scores)
        retained_authors, retained = follow_only._scored_posts(edges, scores)
        links = follow_only._direct_links(index, follow_only._matched_posts(scored))
        rq1 = follow_only._rq1(topic, scored, authors, follow_only._matched_posts(retained), retained_authors,
                               scores, links, {})
        baseline = (rq1["primary"], rq1["secondary"]["quote_minus_repost"], rq1["secondary"]["reply_minus_quote"])
        published[topic] = tuple((row["posts"], f"{row['estimate']:.6f}") for row in baseline)
        headline[topic] = baseline
    monkeypatch.setattr(t53, "PUBLISHED", published)
    return project, headline, index


def test_jaccard_uses_full_lists_with_focal_accounts_removed(prepared):
    _, _, index = prepared
    # The lists share one followee, which is also marked for top-1% trimming.
    assert index.top[index.targets.searchsorted(101)]
    metrics, empty_pairs = t53._pair_metrics(index, [(S, A), (R, A), (X, A)])
    assert metrics[S, A] == pytest.approx((1 / 3, log1p(1), log1p(3)))
    assert metrics[R, A] == pytest.approx((1, log1p(2), log1p(2)))
    assert metrics[X, A].jaccard == 0
    assert not empty_pairs


def test_empty_union_is_zero_and_counted():
    class DirectOnlyIndex:
        users = np.array([A, R])

        def outgoing(self, position):
            return self.users[[1 - position]]

    metrics, empty_pairs = t53._pair_metrics(DirectOnlyIndex(), [(R, A)])
    assert metrics[R, A] == (0, 0, 0)
    assert empty_pairs == {(R, A)}


def test_t53_cli_reproduces_score_and_uses_equal_posts_with_deterministic_author_blocks(prepared, tmp_path, capsys):
    project, headline, _ = prepared
    output = tmp_path / "public" / "t53.json"
    argv = ["--topic", "all", "--output", str(output)]
    assert t53.main(argv, project=project) == 0
    captured = capsys.readouterr()
    original = output.read_bytes()
    assert t53.main(argv, project=project) == 0
    assert output.read_bytes() == original
    assert capsys.readouterr() == captured
    assert not captured.err

    result = read_json(output)
    assert (result["bootstrap_seed"], result["bootstrap_draws"]) == (20261210, 999)
    assert set(result["topics"]) == set(t53.ROLES)
    for topic, report in result["topics"].items():
        rows = report["contrasts"]
        for (left, right), baseline in zip(CONTRASTS, headline[topic], strict=True):
            row = rows[f"{left}_minus_{right}"]
            score = row["score"]
            for key in ("estimate", "posts", "authors", "bootstrap_stream_name"):
                assert score[key] == baseline[key]
            assert score["interval95"] == baseline["author_bootstrap_pp"]["interval95"]
            for metric in ("jaccard", "reactor_log_followees", "length_adjusted_jaccard"):
                assert (row[metric]["posts"], row[metric]["authors"]) == (score["posts"], score["authors"])
            assert row["empty_union_pairs"] == 0
        # The three post gaps are 5/12, 1/2 and -2/3, despite unequal layer sizes.
        # The two posts by A stay together, so the all-A resample averages -1/8.
        reply_repost = rows["reply_minus_repost"]
        assert reply_repost["jaccard"]["estimate"] == pytest.approx(100 / 12)
        assert reply_repost["jaccard"]["interval95"] == pytest.approx([-100 / 8, 50])
        assert (reply_repost["jaccard"]["posts"], reply_repost["jaccard"]["authors"]) == (3, 2)
        assert (rows["quote_minus_repost"]["jaccard"]["estimate"],
                rows["reply_minus_quote"]["jaccard"]["estimate"]) == pytest.approx((100 / 24, 125 / 3))
        assert reply_repost["length_by_layer"]["reply"] == pytest.approx({
            "reactor_observations": 4,
            "mean_log_reactor_followees": (log1p(2) + log1p(1)) / 2,
            "median_log_reactor_followees": (log1p(2) + log1p(1)) / 2,
            "mean_log_shorter_followee_list": (log1p(2) + 3 * log1p(1)) / 4,
        })
        length_gaps = ((log1p(2) + log1p(1)) / 2 - log1p(2),
                       log1p(2) - (log1p(3) + log1p(1)) / 2,
                       log1p(1) - log1p(2))
        assert reply_repost["reactor_log_followees"]["estimate"] == pytest.approx(sum(length_gaps) / 3)
        assert report["length_adjustment"]["fit_pairs"] == 8
        assert report["empty_union_scored_pairs"] == 0

    public = original.decode("utf-8") + captured.out
    for value in (*PRIVATE_STRINGS, *(str(value) for value in (A, B, R, S, T, X, U, *POSTS))):
        assert value not in public


@pytest.mark.parametrize("change", ["posts", "score"])
def test_reproduction_failure_stops_output(prepared, tmp_path, monkeypatch, capsys, change):
    project, _, _ = prepared
    topic = "russia_ukraine"
    (count, estimate), *secondary = t53.PUBLISHED[topic]
    changed = (count + 1, estimate) if change == "posts" else (count, "99.000")
    monkeypatch.setitem(t53.PUBLISHED, topic, (changed, *secondary))
    output = tmp_path / "should_not_exist.json"
    assert t53.main(["--topic", topic, "--output", str(output)], project=project) == 1
    assert not output.exists()
    error = capsys.readouterr().err
    assert ("post count differs" if change == "posts" else "score differs") in error


def test_residualize_removes_both_length_terms_and_their_interaction():
    metrics = {(index, index + 10): t53.PairMetrics(.01 + .02 * author + .03 * reactor + .04 * author * reactor,
                                                  reactor, author)
               for index, (author, reactor) in enumerate(((1, 1), (1, 2), (2, 1), (2, 2), (1, 3)))}
    residuals, model = t53._residualize(metrics)
    assert list(residuals.values()) == pytest.approx([0] * len(metrics))
    assert model["coefficients_pp"] == pytest.approx({"intercept": 1, "log_author": 2, "log_reactor": 3, "interaction": 4})
