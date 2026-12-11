import gzip
from hashlib import md5
import shutil

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from wtad import cli, comparison, comparison_extract, period_split, proximity
from wtad.config import PROJECT_ROOT, DataPaths
from wtad.follow_index import FollowIndex, build_index, private_directory
from wtad.pass1 import MEMBERS_PER_CHUNK, SCHEMAS, pass1_reuse_state
from wtad.pass1_state import CONFIG_FILES, PASS1_MODULES, RELEASE_MANIFEST, file_sha256, read_json, verified_inputs, write_json
from wtad.pass2_text import TOPICS
from wtad.results_manifest import MANIFEST, write_manifest
from wtad.rq1 import CONTRASTS, LAYERS, contrast_name

IP, RU = TOPICS
BEFORE, AFTER = 202402052359, 202402060000
ACTOR, AUTHOR, POST = 750_000_000, 760_000_000, 9_870_000_000_000_000


def _parquet(path, rows, schema=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path)
    return path.stat().st_size


def _ordinary_ids(sampled):
    for post in range(POST, POST + 10000):
        lower = int.from_bytes(md5(f"{comparison.SEED}:{post}".encode()).digest()[8:], "little")
        if (lower % 10 == 0) == sampled:
            yield post


def _text(post, author=1, **fields):
    return dict(post_id=post, user_id=author, date=BEFORE, lang_eng=True, in_window=True,
                text="Invented fixture words", member_ordinal=0, row_in_member=0) | fields


def _action(post, layer, actor, author=1, **fields):
    return dict(actor=actor, target_author=author, target_post_id=post, layer=layer, time=BEFORE,
                time_kind="source_post" if layer == "repost" else "action", flags=[],
                source_post_id=POST + 11000, member_ordinal=0, row_in_member=0) | fields


@pytest.fixture
def extract_inputs(tmp_path):
    project = tmp_path / "project"
    for name in (*CONFIG_FILES, *PASS1_MODULES, "config/pass2.toml"):
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PROJECT_ROOT / name, path)
    paths = DataPaths(tmp_path / "private")
    verified = paths.derived / RELEASE_MANIFEST
    verified.parent.mkdir(parents=True)
    write_json(verified, {"files": {name: {"bytes": 1, "sha256": "0" * 64}
                                    for name in ("user_posts.tar.gz", "interactions.csv.gz")}})
    source = paths.derived / "pass1"
    reuse = pass1_reuse_state(project, verified_inputs(verified), None, MEMBERS_PER_CHUNK)
    sampled, unsampled = _ordinary_ids(True), _ordinary_ids(False)
    good, foreign, outside, term, reply, quote, one, absent = [next(sampled) for _ in range(8)]
    cohort, neither, ip_post, ru_post, ip_single = [next(unsampled) for _ in range(5)]
    posts = [_text(post) for post in (good, term, reply, quote, one, cohort, neither, ip_post, ip_single)]
    posts += [_text(foreign, lang_eng=False), _text(outside, in_window=False),
              _text(ru_post, author=6, date=AFTER)]
    actions = [_action(post, layer, actor) for post in (good, foreign, outside, term, reply, quote, absent)
               for layer, actor in (("repost", 4), ("reply", 5))]
    actions += [
        _action(good, "repost", 4, source_post_id=POST + 11001),
        _action(good, "quote", 11, flags=["self_edge"]),
        _action(good, "quote", 1),
        _action(good, "quote", 12, author=9),
        _action(good, "quote", -1),
        _action(good, "quote", None),
        _action(good, "quote", 12, author=None),
        _action(-1, "quote", 12),
        _action(None, "quote", 12),
        _action(term, "reply", 1, source_post_id=reply, flags=["self_edge"]),
        _action(term, "quote", 1, source_post_id=quote),
        _action(one, "repost", 4),
        _action(cohort, "repost", 2),
        _action(cohort, "reply", 3),
        _action(cohort, "quote", 6),
        _action(cohort, "quote", 4),
        _action(neither, "repost", 4),
        _action(neither, "reply", 5),
    ]
    tables = {"actions": actions, "authored_text": posts,
              "authored_text_candidates": [_text(term, matched_terms=["invented"])]}
    files = {}
    for table, rows in tables.items():
        file = source / table / "chunk-000000.parquet"
        files[table] = {"name": file.name, "bytes": _parquet(file, rows, SCHEMAS[table])}
    pass1 = source / "pass1_manifest.json"
    write_json(pass1, reuse | {"scope": "full", "member_ranges": {
        "chunk": {"member_range": [0, 1], "files": files},
    }})

    pass2 = paths.derived / "pass2"
    sizes = {}
    for topic, post, author in ((IP, ip_post, 1), (RU, ru_post, 6)):
        retained = [_action(post, layer, actor, author) for layer in LAYERS for actor in (author + 1, author + 2)]
        if topic == IP:
            retained.append(_action(ip_single, "reply", 2))
        for name, data in ((f"interactions_{topic}.parquet", retained), (f"users_{topic}.parquet", [{"user": author}])):
            sizes[name] = _parquet(pass2 / name, data)
    receipt = pass2 / "pass2_manifest.json"
    write_json(receipt, {"scope": "full", "source_directory": "pass1", "primary_k": 3,
                         "pass1_reuse_key": reuse["reuse_key"], "private_output_bytes": {"interfaces": sizes}})
    return paths, project, receipt, (good, cohort, ip_post, ru_post, ip_single)


def test_extract_rules_manifest_and_reuse(extract_inputs, monkeypatch, capsys):
    paths, project, pass2, posts = extract_inputs
    good, cohort, ip_post, ru_post, ip_single = posts
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)
    monkeypatch.setenv("WTAD_DATA_ROOT", str(paths.root))
    assert cli.main(["comparison-extract"]) == 0
    assert capsys.readouterr().out == "comparison-extract: wrote or reused comparison/manifest.json\n"
    dest = paths.derived / "comparison"
    assert {(row["post_id"], row["author"], row["date"], row["sampled"],
             row["topic_israel_palestine"], row["topic_russia_ukraine"])
            for row in pq.read_table(dest / "posts.parquet").to_pylist()} == {
        (good, 1, BEFORE, True, False, False), (cohort, 1, BEFORE, False, False, False),
        (ip_post, 1, BEFORE, False, True, False), (ip_single, 1, BEFORE, False, True, False),
        (ru_post, 6, AFTER, False, False, True),
    }
    reactions = pq.read_table(dest / "reactions.parquet").to_pylist()
    assert sorted((r["post_id"], r["author"], r["actor"], r["layer"]) for r in reactions) == sorted([
        (good, 1, 4, "repost"), (good, 1, 5, "reply"), (cohort, 1, 2, "repost"), (cohort, 1, 3, "reply"),
    ])
    saved = read_json(dest / "manifest.json")
    assert saved["row_counts"] == {"posts": 5, "reactions": 4}
    assert saved["seed"] == 20261214 and saved["pass2_manifest_sha256"] == file_sha256(pass2)
    assert saved["pass1_reuse_key"] == read_json(pass2)["pass1_reuse_key"]
    assert saved["file_sha256"] == {f"{name}.parquet": file_sha256(dest / f"{name}.parquet")
                                    for name in ("posts", "reactions")}
    monkeypatch.setattr(comparison_extract.duckdb, "connect", lambda **kw: pytest.fail("Extract was rebuilt"))
    assert comparison_extract.run_comparison_extract(paths, project=project) == dest / "manifest.json"
    write_json(pass2, read_json(pass2) | {"new_receipt": True})
    with pytest.raises(ValueError, match="fresh private comparison directory"):
        comparison_extract.run_comparison_extract(paths, project=project)


def test_extract_refuses_changed_pass1_key_and_public_directory(extract_inputs):
    paths, project, _, _ = extract_inputs
    comparison_extract.run_comparison_extract(paths, project=project)
    manifest = paths.derived / "pass1/pass1_manifest.json"
    verified = paths.derived / RELEASE_MANIFEST
    files = read_json(verified)["files"]
    files["user_posts.tar.gz"]["sha256"] = "1" * 64
    write_json(verified, {"files": files})
    state = pass1_reuse_state(project, verified_inputs(verified), None, MEMBERS_PER_CHUNK)
    write_json(manifest, read_json(manifest) | state)
    with pytest.raises(ValueError, match="fresh private comparison directory"):
        comparison_extract.run_comparison_extract(paths, project=project)
    with pytest.raises(ValueError, match="outside the repository"):
        comparison_extract.run_comparison_extract(DataPaths(project / "private"), project=project)


def test_pairing_matches_all_groups_without_replacement_and_is_order_independent():
    P = comparison.Profile
    topic = {1: P(10, 20, (2, 1, 0), 8), 2: P(10, 20, (3, 1, 0), 15), 3: P(11, 21, (4, 2, 1), 0)}
    other = {
        (4, 12): P(12, 20, (3, 1, 0), 14), (5, 10): P(10, 21, (2, 1, 0), 8),
        (6, 10): P(10, 20, (4, 1, 0), 8), (7, 10): P(10, 20, (2, 1, 1), 8),
        (8, 10): P(10, 20, (2, 1, 0), 16), (9, 11): P(11, 21, (7, 3, 1), 0),
    }
    paired = comparison._pair(topic, other, False, comparison._rng("fixture.all"))
    assert len(topic) - len(paired) == 1
    assert set(paired.values()) == {(4, 12), (9, 11)}
    for post, candidate in paired.items():
        assert topic[post].month == other[candidate].month
        assert topic[post].group(False) == other[candidate].group(False)
    assert comparison._pair(dict(reversed(topic.items())), dict(reversed(other.items())), False,
                            comparison._rng("fixture.all")) == paired

    topic = {1: P(10, 20, (1, 1, 0), 8), 2: P(11, 20, (1, 1, 0), 8), 3: P(12, 20, (1, 1, 0), 8)}
    other = {(4, 10): P(10, 24, (1, 1, 0), 8), (5, 10): P(10, 19, (1, 1, 0), 99),
             (6, 11): P(11, 21, (1, 1, 0), 8), (7, 13): P(13, 20, (1, 1, 0), 8),
             (8, 10): P(10, 21, (1, 1, 0), 8), (9, 10): P(10, 20, (2, 1, 0), 8)}
    paired = comparison._pair(topic, other, True, comparison._rng("fixture.same"))
    assert paired[1] in {(5, 10), (8, 10)} and paired[2] == (6, 11) and 3 not in paired
    assert len({candidate[0] for candidate in paired.values()}) == len(paired)
    assert comparison._pair(dict(reversed(topic.items())), dict(reversed(other.items())), True,
                            comparison._rng("fixture.same")) == paired


def _index(paths, project, following):
    paths.raw.mkdir(parents=True, exist_ok=True)
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        stream.writelines(f"{actor},{target}\n" for actor, targets in following.items() for target in targets)
    build_index(paths, project)
    return FollowIndex(private_directory(paths, project) / "index")


def test_joint_reference_hand_calculation_and_shared_author_draws(tmp_path):
    paths = DataPaths(tmp_path / "private")
    author = 1
    following = {author: (900, 901)}
    first, second = {}, {}
    for i in range(50):
        reply, repost = 100 + i * 2, 101 + i * 2
        following[reply] = (900, 902) if i < 25 else (903, 904)
        following[repost] = (903, 904) if i < 25 else (900, 902)
        (first if i < 25 else second)[i] = {"reply": [(reply, author)], "repost": [(repost, author)]}
    following.update({400: (author,), 401: (900,), 402: (author, 902), 403: (400,)})
    index = _index(paths, tmp_path / "project", following)
    check = comparison._scorability(index)
    pairs = [(400, author), (401, author), (402, author), (400, 403), (404, author), (author, 400)]
    rows = list(proximity.score_pairs(index, pairs))
    assert [check(pair) for pair in pairs] == [False, True, True, False, False, False]
    assert all(check((row["actor"], row["target_author"])) == (row["status"] == "scorable") for row in rows)
    scores = comparison._joint_scores(index, first, second)
    # In the one degree-2 bin, the 50 zeros have midrank 0.25 and the 50 ones have midrank 0.75.
    # Topic reply minus repost is 75 - 25 = 50, other posts is 25 - 75 = -50, difference is 100.
    assert len(scores) == 100 and set(scores.values()) == {0.25, 0.75}
    a = comparison._gaps(first, dict.fromkeys(first, author), scores, "reply", "repost")
    b = comparison._gaps(second, dict.fromkeys(second, author), scores, "reply", "repost")
    assert comparison._paired_estimates(a, b, comparison._rng("fixture.joint")) == [
        {"estimate": 50, "ci95": [50, 50]}, {"estimate": -50, "ci95": [-50, -50]},
        {"estimate": 100, "ci95": [100, 100]},
    ]
    shared = {1: (5.0, 1), 2: (0.0, 1), 3: (-10.0, 2)}
    draws = comparison._author_draws(shared, shared, comparison._rng("fixture.shared"))
    assert np.ptp(draws[:, 0]) > 0
    np.testing.assert_array_equal(draws[:, 2], np.zeros(999))
    union = comparison._author_draws({1: (1.0, 1)}, {2: (2.0, 1)}, comparison._rng("fixture.union"))
    assert np.isfinite(union[:, 2]).any() and np.isnan(union[:, 2]).any()


def test_balance_thresholds_and_readings():
    P = comparison.Profile
    first = [P(1, 20, (1, 2, 0), 16), P(1, 20, (1, 3, 0), 16)]
    other = [P(1, 20, (1, 2, 0), 16), P(1, 20, (1, 2, 0), 16)]
    balance = comparison._balance(first, other)
    assert balance["reply"]["topic_mean"] == pytest.approx((np.log(3) + np.log(4)) / 2)
    assert balance["reply"]["other_posts_mean"] == pytest.approx(np.log(3))
    assert balance["reply"]["standardised_mean_difference"] == pytest.approx(np.sqrt(2))
    assert balance["author_followers"]["standardised_mean_difference"] == 0

    for sign in (-1, 1):
        topic = {"estimate": 3 * sign, "ci95": [-4, 4]}
        other = {"estimate": 2 * sign, "ci95": sorted([sign, 3 * sign])}
        difference = {"estimate": sign, "ci95": sorted([0.1 * sign, 2 * sign])}
        assert comparison._readings(True, True, topic, other, difference) == (True, True)
        assert comparison._readings(False, True, topic, other, difference) == (None, None)
        assert comparison._readings(True, False, topic, other, difference) == (None, None)
        assert comparison._readings(True, True, topic | {"estimate": -sign}, other,
                                    difference | {"ci95": [-1, 1]}) == (False, False)
        assert comparison._readings(True, True, topic, other | {"ci95": sorted([0, sign])},
                                    difference | {"ci95": sorted([0, sign])}) == (False, False)

    reactions = {"reply": [(2, 1)], "repost": [(3, 1)]}
    paired = {post: (post + 2000, 1) for post in range(1000)}
    scores = {(2, 1): 0.75, (3, 1): 0.25}
    topic_posts, other_posts = dict.fromkeys(paired, reactions), dict.fromkeys(paired.values(), reactions)
    profiles = dict.fromkeys(paired, first[0])
    balanced = dict.fromkeys(paired.values(), first[0])
    imbalanced = dict.fromkeys(paired.values(), first[1])
    for pairs, others, enough, good_balance in ((dict(list(paired.items())[:-1]), balanced, False, True),
                                                (paired, imbalanced, True, False),
                                                (paired, balanced, True, True)):
        row = comparison._comparison_contrast("fixture.conditions", pairs, topic_posts, other_posts,
                                             profiles, others, scores, "reply", "repost", False)
        assert (row["enough_pairs"], row["balanced"]) == (enough, good_balance)
        assert (row["also_there"], row["differs"]) == ((True, False) if enough and good_balance else (None, None))


@pytest.fixture
def outcome_inputs(tmp_path, monkeypatch):
    project = tmp_path / "project"
    (project / "config").mkdir(parents=True)
    (project / "results").mkdir()
    shutil.copyfile(PROJECT_ROOT / "config/pass2.toml", project / "config/pass2.toml")
    shutil.copyfile(PROJECT_ROOT / "analysis_plan.md", project / "analysis_plan.md")
    paths = DataPaths(tmp_path / "private")
    monkeypatch.setenv("WTAD_DATA_ROOT", str(paths.root))
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)

    following = {AUTHOR: (11, 12), ACTOR + 120: (AUTHOR,)}
    following.update({ACTOR + i: ((11, 13) if i % 2 == 0 else (13, 14)) for i in range(120)})
    _index(paths, project, following)
    events, other, posts = [], [], []
    for i in range(130):
        date = BEFORE if i < 59 else AFTER
        events += [_action(POST + i, layer, ACTOR + (i + offset) % 120, AUTHOR, time=date)
                   for offset, layer in enumerate(("reply", "repost", "quote"))
                   if i < 120 or layer != "repost"]
        row = dict(author=AUTHOR, date=date, sampled=False, topic_israel_palestine=True,
                   topic_russia_ukraine=False)
        posts.append(dict(post_id=POST + i, **row))
        if i < 120:
            post = POST + 500 + i
            posts.append(dict(post_id=post, **(row | {"sampled": True, "topic_israel_palestine": False})))
            other += [dict(post_id=post, author=AUTHOR, actor=ACTOR + (i + offset) % 120, layer=layer)
                      for offset, layer in enumerate(("reply", "repost", "quote"))]
    other.append(dict(post_id=POST + 500, author=AUTHOR, actor=ACTOR + 120, layer="quote"))
    pass2 = paths.derived / "pass2"
    sizes = {name: _parquet(pass2 / name, rows) for name, rows in (
        (f"interactions_{IP}.parquet", events), (f"users_{IP}.parquet", [{"user": AUTHOR, "evidence_posts": 0}]),
    )}
    receipt = pass2 / "pass2_manifest.json"
    inputs = {"pass1_reuse_key": "1" * 64}
    write_json(receipt, {"scope": "full", "source_directory": "pass1", "primary_k": 3,
                         "private_output_bytes": {"interfaces": sizes}, **inputs})
    inputs["pass2_manifest_sha256"] = file_sha256(receipt)
    proximity.run_proximity(paths, IP, project)
    directory = paths.derived / "comparison"
    _parquet(directory / "posts.parquet", posts)
    _parquet(directory / "reactions.parquet", other)
    write_json(directory / "manifest.json", inputs | {
        "seed": comparison.SEED,
        "file_sha256": {f"{name}.parquet": file_sha256(directory / f"{name}.parquet")
                        for name in comparison_extract.OUTPUTS},
    })

    published = {contrast_name(left, right): {"estimate": 0.0, "posts": 130 if right == "quote" else 120,
                                             "authors": 1} for left, right in CONTRASTS}
    all_reference = project / "results" / f"follow_null_exploratory_all_{IP}.json"
    cohort_reference = project / "results" / f"follow_only_{IP}.json"
    write_json(all_reference, {"contrasts": {name: {"primary_reference": row} for name, row in published.items()}})
    write_json(cohort_reference, {"rq1": {"primary": published["reply_minus_repost"],
                                        "secondary": {name: row for name, row in published.items()
                                                      if name != "reply_minus_repost"}}})
    return project, all_reference, cohort_reference


def test_guards_stop_before_work_on_changed_public_references(outcome_inputs, monkeypatch, capsys):
    project, all_reference, cohort_reference = outcome_inputs
    all_results, cohort_results = read_json(all_reference), read_json(cohort_reference)
    name = "quote_minus_repost"
    all_results["contrasts"][name]["primary_reference"]["estimate"] = 0.0001
    write_json(all_reference, all_results)
    monkeypatch.setattr(comparison, "_private_extract", lambda *a: pytest.fail("Comparison must guard first"))
    with pytest.raises(SystemExit) as failure:
        cli.main(["comparison", "--topic", IP])
    assert failure.value.code == 1
    assert "all_accounts quote_minus_repost differs from the published" in capsys.readouterr().err
    all_results["contrasts"][name]["primary_reference"]["estimate"] = 0.0
    write_json(all_reference, all_results)
    cohort_results["rq1"]["primary"]["estimate"] = -0.0001
    write_json(cohort_reference, cohort_results)
    with pytest.raises(SystemExit, match="1"):
        cli.main(["comparison", "--topic", IP])
    assert "same_authors reply_minus_repost differs from the published" in capsys.readouterr().err

    cohort_results["rq1"]["primary"]["posts"] -= 1
    write_json(cohort_reference, cohort_results)
    monkeypatch.setattr(period_split, "_paired_estimates", lambda *a: pytest.fail("Period split must guard first"))
    with pytest.raises(SystemExit, match="1"):
        cli.main(["period-split", "--topic", IP])
    assert "period counts differ from the published post count" in capsys.readouterr().err
    assert not (project / "results" / f"comparison_{IP}.json").exists()
    assert not (project / "results" / f"period_split_{IP}.json").exists()


def test_commands_publish_aggregate_results_and_split_at_midnight(outcome_inputs, capsys):
    project, _, _ = outcome_inputs
    for command in ("comparison", "period-split"):
        assert cli.main([command, "--topic", IP]) == 0
    assert capsys.readouterr().out.splitlines() == [f"results/comparison_{IP}.json", f"results/period_split_{IP}.json"]
    result = read_json(project / "results" / f"comparison_{IP}.json")
    for population in comparison.POPULATIONS:
        row = result[population]
        assert (row["eligible_topic_posts"], row["paired"], row["unpaired"]) == (130, 120, 10)
        assert row["paired_posts_by_month"] == {"topic": {"2024-02": 120}, "other_posts": {"2024-02": 120}}
        contrast = row["contrasts"]["reply_minus_repost"]
        assert contrast["pairs_of_posts"] == 120 and contrast["authors"] == {"topic": 1, "other_posts": 1}
        assert contrast["difference"] == {"estimate": 0.0, "ci95": [0.0, 0.0]}
        assert contrast["layer_means"] == {key: {"reply": 50, "repost": 50} for key in ("topic", "other_posts")}
        assert contrast["also_there"] is None and contrast["differs"] is None
    assert result["same_authors"]["month_distance"] == {"0": 120}

    split = read_json(project / "results" / f"period_split_{IP}.json")
    for population in ("cohort", "all_accounts"):
        reply = split[population]["reply_minus_repost"]
        assert reply["before"]["posts"] == 59 and reply["after"]["posts"] == 61
        assert reply["before"]["estimate"] == pytest.approx(50 / 59)
        assert reply["after"]["estimate"] == pytest.approx(-50 / 61)
        assert reply["difference"]["ci95"] == pytest.approx([-50 / 61 - 50 / 59] * 2)
        assert reply["posts_without_time"] == 0
        assert split[population]["reply_minus_quote"]["posts_without_time"] == 10

    entries = write_manifest(project)
    for name in (f"results/comparison_{IP}.json", f"results/period_split_{IP}.json"):
        raw = (project / name).read_text(encoding="utf-8")
        assert not any(str(value) in raw for value in (ACTOR, AUTHOR, POST, POST + 59, POST + 500))
        assert not any(f'"{key}"' in raw for key in ("post_id", "author_id", "actor", "target_author", "raw_text"))
        assert entries[name]["provenance_sources"] == "producer"
        assert read_json(project / MANIFEST)["artifacts"][name]["sha256"] == file_sha256(project / name)


def test_small_cells_are_merged_or_suppressed():
    assert comparison._public_histogram(["2024-01"] * 7 + ["2024-02"] * 18 + ["2024-03"] * 3) == {
        "2024-02": 18, "other": 10,
    }
    assert comparison._public_histogram(["2024-01"] * 15 + ["2024-02"] * 12 + ["2024-03"]) == {"2024-01": 15}
    assert comparison._public_histogram(["0"] * 9) == {}
    author = 1
    layers = {"reply": [(2, author)], "repost": [(3, author)]}
    before, after = dict.fromkeys([1], layers), dict.fromkeys(range(2, 12), layers)
    row = period_split._period_contrast("fixture.small", before, after, 2, dict.fromkeys(range(1, 12), author),
                                        {(2, author): 0.75, (3, author): 0.25}, "reply", "repost")
    assert row["before"] == {"estimate": None, "ci95": None, "posts": None, "authors": None}
    assert row["after"]["posts"] == 10
    assert row["difference"] == {"estimate": None, "ci95": None} and row["posts_without_time"] is None
