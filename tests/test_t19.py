import copy
from functools import partial
import gzip
from hashlib import md5
import shutil

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from wtad import cli, core, dry_run, null_reporting
from tests.fixture.generate import _post, _reply, _repost
from tests.test_pass1 import prepare
from wtad.analysis_inputs import require_analysis_inputs
from wtad.config import DataPaths, PROJECT_ROOT, load_pass1
from wtad.follow_index import build_index
from wtad.pass1 import run_pass1
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.pass2 import Settings, manifest_files
from wtad.pass2_tables import export_interfaces, joined_actions, post_index, raw_views, text_populations
from wtad.proximity import run_proximity
from wtad.release_gap import _write_omission_accounts
from wtad.rq1 import LAYERS, prepare_inputs
from wtad.rq1_synthetic import estimate_rq1
from wtad.sensitivity import estimate_sensitivities
from wtad import sensitivity_inputs
from wtad.sensitivity_inputs import SensitivityInputs
from wtad.stance_model import Thresholds

TOPIC = "israel_palestine"
PRIMARY = "reply_minus_repost"


def edge(actor, target, layer, post, *, dual=False, english=True, late=False):
    return {"actor": actor, "target_author": target, "layer": layer, "target_post_id": post,
            "flags": ["dual_action"] if dual else [], "source_post_id": 1000 + actor,
            "source_english": english, "late_target": late}


@pytest.fixture
def planted():
    labels = {user: "AB"[user % 2] for user in range(24)}
    probabilities = {user: .95 if side == "A" else .05 for user, side in labels.items()}
    probabilities.update({0: .82, 18: .77})
    evidence = dict.fromkeys(labels, 5) | {0: 3, 17: 1}
    stance = [{"user": user, "side": "insufficient" if user in (17, 18) else side}
              for user, side in labels.items()]
    rows = [edge(user, (user + 2) % 14, layer, (user + 2) % 14)
            for user in range(14) for layer in LAYERS]
    # Concentrate cross-side replies on one sender and repost events on one pair.
    for target in (1, 3, 5, 7, 9, 11):
        rows.append(edge(0, target, "reply", 100 + target, dual=True, english=False, late=True))
        rows.append(edge(0, target, "quote", 100 + target, dual=True, english=False, late=True))
    rows += [edge(2, 1, "repost", 1, english=False) for _ in range(10)]
    rows += [edge(6, 1, "repost", 101, english=False, late=True)]
    for target in (3, 5, 7, 9, 11, 13):
        rows.append(edge(14, target, "repost", target))
    for user in (17, 18):
        for layer, target in (("repost", 0 if user == 17 else 1), ("reply", 1 if user == 17 else 0),
                              ("quote", 1 if user == 17 else 0)):
            rows.append(edge(user, target, layer, target))
    # Broad-only targets provide enough additional crossing repost pairs to reverse the gap.
    broad = rows + [edge(4, target, "repost", 200 + target) for target in (1, 3, 5, 7, 9, 11, 13)]
    human = {user: (side, "A" if user == 1 else "B" if user == 0 else side,
                    "A" if user == 1 else "B" if user == 0 else side)
             for user, side in labels.items() if user < 12}
    human[12] = ("A", "B", "A")
    human[13] = ("B", "A", "B")
    return SensitivityInputs(rows, evidence, probabilities, Thresholds(.20, .80), (broad, stance),
                             held_out=human, excluded={0}, missing_action_ceilings=dict.fromkeys(LAYERS, 2)), stance


def _effect(variant):
    return variant["estimates"]["contrasts"][PRIMARY]["effect_pp"]


def test_registered_sensitivities_on_planted_effect(planted, tmp_path, monkeypatch):
    inputs, stance = planted
    eligible, labels, attrition = prepare_inputs(inputs.rows, stance)
    rq1 = estimate_rq1(eligible, labels, attrition, 5, np.random.default_rng(11), bootstrap_draws=32)
    # Keep the real sampler and retry path, with a fixture-sized draw cap.
    config = tmp_path / "config"
    config.mkdir()
    shutil.copyfile(PROJECT_ROOT / "config/project.toml", config / "project.toml")
    (config / "nulls.toml").write_text(
        (PROJECT_ROOT / "config/nulls.toml").read_text().replace("samples_per_chain = 512", "samples_per_chain = 8"),
        encoding="utf-8",
    )
    monkeypatch.setattr(null_reporting, "MAX_DRAWS_PER_CHAIN", 16)
    rq1["null_references"] = null_reporting.production_references(eligible, labels, tmp_path)
    result = estimate_sensitivities(inputs, stance, eligible, labels, rq1, 5, draws=99)
    assert set(result) == {"unit", "cohort", "direction", "same_post", "dual_action", "dictionary", "language",
                           "evidence_threshold", "label_threshold", "label_source", "busiest_accounts",
                           "actor_weighting", "label_error", "dependence", "late_targets", "release_coverage"}
    baseline = _effect(result["unit"]["pairs"])
    assert baseline > 0 > _effect(result["unit"]["events"])
    nulls = result["unit"]["matching_nulls"]["estimates"]
    assert all(nulls[layer][unit]["trials"][-1]["draws_per_chain"] == 16
               for layer in LAYERS for unit in ("pair", "event"))
    assert baseline > 0 > _effect(result["cohort"]["union"])
    assert _effect(result["cohort"]["union"]) == _effect(result["cohort"]["layer_specific"])
    attrition = result["cohort"]["common"]["estimates"]["details"]["account_and_edge_attrition"]
    assert attrition["repost"]["pairs_removed"] == 6
    direction = result["direction"]["pairs"]
    assert _effect(direction["AB"]["all"]) > 0 and _effect(direction["BA"]["all"]) == 0
    assert direction["AB"]["sender_side"]["estimates"]["layers"]["reply"]["denominator"] == 13
    posts = result["same_post"]["pooled"]
    ladder = posts["estimates"]["common"]["pairwise"][PRIMARY]
    assert ladder["estimates"]["actor_author_pairs"]["difference"] > 0
    assert ladder["estimates"]["equal_weight_within_post"]["difference"] < 0
    assert ladder["matched_posts"] == 15 and ladder["leave_one_target_author_out"]
    assert "target_author" not in ladder["leave_one_target_author_out"][0]
    assert any(row["contrast"] == PRIMARY and row["variant_scope"].startswith("common/pairwise/")
               and row["reference_denominators"] != row["variant_denominators"] for row in posts["sign_changes"])
    assert result["same_post"]["BA"]["estimates"]["common"]["all_three"][PRIMARY]["within_post_denominator"] == 7
    reversed_variants = [result["dual_action"]["without"], result["language"]["source_and_target_english"],
                         result["dictionary"]["broad"], result["late_targets"]["without_final_14_days"],
                         result["evidence_threshold"]["k5"], result["label_threshold"]["tighter"]]
    for variant in reversed_variants:
        assert _effect(variant) < 0
        change = next(row for row in variant["sign_changes"] if row["contrast"] == PRIMARY)
        assert change["reason"] and change["reference_scope"] == "common" and change["variant_scope"] != "common"
        assert set(change["variant_denominators"]) == {"reply", "repost"}
    late = result["late_targets"]["without_final_14_days"]["estimates"]["details"]
    assert late["matched_posts"]["all_three"] < late["baseline_matched_posts"]["all_three"]
    assert _effect(result["evidence_threshold"]["k1"]) < baseline
    assert result["label_threshold"]["frozen"]["estimates"]["details"]["cutoffs"] == {"b_max": .20, "a_min": .80}
    looser = result["label_threshold"]["looser"]
    assert looser["estimates"]["details"]["cutoffs"] == {"b_max": .25, "a_min": pytest.approx(.75)}
    assert _effect(looser) < baseline
    produced, human = (result["label_source"][variant]["estimates"] for variant in ("production", "human"))
    assert produced["details"]["matched_label_accounts"] == 12
    assert produced["layers"]["reply"]["denominator"] == human["layers"]["reply"]["denominator"]
    assert _effect({"estimates": produced}) != _effect({"estimates": human})
    removed = result["busiest_accounts"]["without_ten_busiest"]["estimates"]
    assert removed["details"]["removed_accounts"] == 10
    assert removed["details"]["account_and_edge_attrition"]["reply"]["cohort_accounts"] == 4
    assert _effect(result["busiest_accounts"]["without_ten_busiest"]) != baseline
    assert _effect(result["actor_weighting"]["actor_balanced"]) < baseline
    assert result["actor_weighting"]["actor_balanced"]["estimates"]["layers"]["reply"]["denominator"] == 14
    error = result["label_error"]["estimates"]
    assert error["held_out_posteriors_by_assigned_side"]["A"] == {"alpha": 3, "beta": 6, "wrong": 2, "correct": 5}
    assert error["contrasts_pp"]["pairs"][PRIMARY]["defined_draws"] == 99
    assert error["contrasts_pp"]["pairs"][PRIMARY]["median"] < baseline
    assert set(result["dependence"]["estimates"]) == {"scope", "unit", "layers", "dyadic", "actor", "target"}
    assert _effect(result["release_coverage"]["exclude_accounts"]) < 0
    assert result["release_coverage"]["bounds"]["estimates"]["layers"]["pairs"]["reply"]["bounds"] == pytest.approx(
        [6 / 22, 8 / 22])


@pytest.fixture
def retained(tmp_path, monkeypatch, planted):
    inputs, stance = planted
    monkeypatch.setenv("WTAD_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("WTAD_CODING_ROOT", str(tmp_path / "private"))
    shutil.copytree(PROJECT_ROOT / "config", tmp_path / "config", ignore=shutil.ignore_patterns("paths.local.toml"))
    nulls = tmp_path / "config/nulls.toml"
    nulls.write_text(nulls.read_text().replace("samples_per_chain = 512", "samples_per_chain = 8"), encoding="utf-8")
    monkeypatch.setattr(null_reporting, "MAX_DRAWS_PER_CHAIN", 16)
    derived = tmp_path / "derived/pass2"
    derived.mkdir(parents=True)
    interactions = derived / f"interactions_{TOPIC}.parquet"
    users = derived / f"users_{TOPIC}.parquet"
    pq.write_table(pa.Table.from_pylist(inputs.rows), interactions)
    pq.write_table(pa.Table.from_pylist([
        {"user": user, "evidence_posts": count, "evidence_post_ids": list(range(count))}
        for user, count in inputs.evidence.items()]), users)
    write_json(derived / "pass2_manifest.json", {
        "scope": "full", "source_directory": "pass1", "primary_k": 3, "pass1_reuse_key": "invented-pass1",
        "private_output_bytes": {"interfaces": {p.name: p.stat().st_size for p in (interactions, users)}},
    })
    return tmp_path


def test_dry_run_cli_uses_random_labels_and_writes_only_allowed_diagnostics(retained, monkeypatch, planted, capsys):
    inputs, _ = planted
    users = [{"user": user, "evidence_posts": count} for user, count in inputs.evidence.items()]
    assigned = dry_run.random_stance(users, 42, 3)
    assert assigned == dry_run.random_stance(reversed(users), 42, 3)
    assert assigned != dry_run.random_stance(users, 43, 3)
    assert len(assigned) == 23 and {row["side"] for row in assigned} == {"A", "B"}
    assert {row["user"] for row in assigned} == set(inputs.evidence) - {17}
    monkeypatch.setattr(dry_run, "run_dry_run", partial(dry_run.run_dry_run, project=retained))
    with pytest.raises(SystemExit) as error:
        cli.main(["dry-run", "--topic", TOPIC, "--seed", "42"])
    assert error.value.code == 2
    capsys.readouterr()
    assert cli.main(["dry-run", "--topic", TOPIC, "--random-labels", "--seed", "42"]) == 0
    assert not any(capsys.readouterr())
    output = retained / f"results/dry_run_{TOPIC}.json"
    assert list(output.parent.iterdir()) == [output]
    result = read_json(output)
    assert set(result) == set(dry_run.SCHEMA)
    assert result["peak_memory_bytes"] > 0
    assert all(value > 0 for value in result["runtime_seconds"].values())
    assert result["graph_sizes"]["proxy_labellable_accounts"] == 23
    graph = result["graph_sizes"]
    assert sum(fold["events"] for fold in graph["folds"].values()) == sum(
        layer["events"] for layer in graph["common_layers"].values())
    for unit in ("pair", "event"):
        for trials in result["mcmc_diagnostics"][unit].values():
            assert all(set(trial) == {"draws_per_chain", "acceptance", "iact_draws", "ess", "r_hat"}
                       for trial in trials)
            assert trials[-1]["draws_per_chain"] == 16
    projection = result["projected_real_runtime_seconds"]
    assert projection["maximum_retry_schedule"] >= projection["same_retry_schedule"] > 0


@pytest.mark.parametrize("forbidden", ["share", "effect_pp", "interval95", "matrix_cell", "tail_probability"])
def test_dry_run_writer_rejects_forbidden_nested_key(retained, monkeypatch, forbidden):
    dry_run.run_dry_run(TOPIC, 1, project=retained)
    output = retained / f"results/dry_run_{TOPIC}.json"
    original = output.read_bytes()
    invalid = copy.deepcopy(read_json(output))
    invalid["mcmc_diagnostics"]["event"]["reply"][0][forbidden] = .5
    with pytest.raises(ValueError, match="allowed output schema"):
        dry_run.write_dry_run(output, invalid)
    assert output.read_bytes() == original


def test_core_cli_writes_one_versioned_sensitivity_json(retained, monkeypatch, planted):
    from wtad import production, proximity
    from wtad.report_checker import check_report
    from wtad.results_manifest import write_manifest
    from wtad.rq3 import run_real

    inputs, stance = planted
    paths = DataPaths(retained)
    project = retained / "project"
    project.mkdir()
    shutil.copytree(retained / "config", project / "config")
    paths.raw.mkdir()
    monkeypatch.setattr(proximity, "MIN_BIN_PAIRS", 4)
    with gzip.open(paths.raw / "followers.csv.gz", "wt") as stream:
        for user in inputs.evidence:
            stream.write(f"{user},{100 + user % 3}\n{user},{120 + user % 5}\n")
    build_index(paths, project)
    run_proximity(paths, TOPIC, project)
    pq.write_table(pa.Table.from_pylist([
        row | {"evidence_ids": list(range(inputs.evidence[row["user"]]))} for row in stance]),
        retained / "approved.parquet")
    (project / "analysis_plan.md").write_text(f"FROZEN 2026-12-07\nG2 PRIMARY {TOPIC} 2026-12-08\n", encoding="utf-8")
    monkeypatch.setattr(core, "run_core", partial(core.run_core, project=project))
    assert cli.main(["core", "--topic", TOPIC, "--stance", str(retained / "approved.parquet")]) == 0
    artifact, = (project / "results").glob("sensitivity_*.json")
    result = read_json(artifact)
    assert set(result) == {"schema_version", "topic", "generation", "variants"}
    assert result["schema_version"] == 1 and result["topic"] == TOPIC
    assert result["variants"]["label_error"]["status"] == "unavailable"
    assert result["variants"]["dictionary"]["broad"]["reason"]
    assert _effect(result["variants"]["unit"]["pairs"]) > 0
    rq1 = read_json(project / "results/rq1.json")
    assert result["variants"]["unit"]["matching_nulls"]["estimates"] == rq1["null_references"]
    decomposition = read_json(project / "results" / f"rq2_decomposition_{TOPIC}.json")
    primary = decomposition["variants"][proximity.PRIMARY]["pooled_directed_pairs"]
    assert primary["delta"] == pytest.approx(primary["composition"] + primary["within_stratum_rate"])
    headline = decomposition["variants"][proximity.PRIMARY]["same_post_ladder"]["estimates"]["equal_weight_within_post"]
    assert headline["author_bootstrap_pp"]["interval95"] is not None
    assert "target_author" not in headline["leave_one_target_author_out"][0]
    run_real(TOPIC, retained / "approved.parquet", project=project)
    shutil.copy(PROJECT_ROOT / "results/s2_twitter2010.json", project / "results")
    for topic in (TOPIC, "russia_ukraine"):
        reliability = {"paired_users": 80, "value": .7}
        criteria = {"development_reliability": reliability, "attainable_precision": {"value": 2.5},
                    "predicted_minority_accounts": {"value": 110}, "matched_target_posts": {"value": 50}}
        write_json(project / "results" / f"g2_{topic}.json", {"criteria": criteria})
    paths = production.figures(project)
    assert len(paths) == 12
    assert (project / "figures" / f"rq2_decomposition_{TOPIC}.pdf").is_file()
    write_manifest(project)
    source = PROJECT_ROOT / "report/draft/results.md"
    output = project / "render.md"
    checked, issues = check_report(source, project, render_to=output)
    assert checked and not issues
    assert "[[RESULT" in output.read_text(encoding="utf-8")


def test_owner_archive_rebuilds_broad_evidence_and_authored_language(tmp_path, monkeypatch):
    reserved = [post for post in range(100, 300)
                if int.from_bytes(md5(f"20261130:{post}".encode()).digest()[8:], "little") % 100 < 30]
    target = _post(10, 1, text="A Gaza discussion")
    broad_target = _post(20, 1, text="A ceasefire discussion")
    assert 10 not in reserved and 20 not in reserved
    records = {"target": target, "broad_target": broad_target,
               "foreign": _post(50, 0, langs=["deu"], **_reply(target)),
               "english": _post(51, 0, **_reply(target)),
               "broad_repost": _repost(52, 0, broad_target)}
    for i, post in enumerate(reserved[:8]):
        user = i // 4
        term = "Gaza" if i % 4 < 2 else "ceasefire"
        records[f"evidence_{i}"] = _post(post, user, text=f"{term} synthetic evidence {i}")
    paths = prepare(tmp_path / "data", records)
    project = tmp_path / "project"
    project.mkdir()
    shutil.copytree(PROJECT_ROOT / "config", project / "config", ignore=shutil.ignore_patterns("paths.local.toml"))
    (project / "analysis_plan.md").write_text("FROZEN 2026-12-06\n", encoding="utf-8")
    monkeypatch.setenv("WTAD_DATA_ROOT", str(paths.root))
    monkeypatch.setenv("WTAD_CODING_ROOT", str(tmp_path / "coding"))
    pass1 = run_pass1(paths, workers=1)
    window = load_pass1(project)
    settings = Settings.load(project, window)
    retained = paths.derived / "pass2"
    retained.mkdir()
    with duckdb.connect() as db:
        raw_views(db, manifest_files(paths.derived / "pass1", pass1), settings, window)
        post_index(db)
        joined_actions(db)
        text_populations(db, settings, 202403050000)
        interfaces = export_interfaces(db, retained, TOPIC)
    manifest = retained / "pass2_manifest.json"
    write_json(manifest, {"scope": "full", "source_directory": "pass1", "primary_k": 3,
                          "pass1_reuse_key": pass1["reuse_key"], "anchor_dictionary": "strict",
                          "private_output_bytes": {"interfaces": {p.name: p.stat().st_size for p in interfaces}}})
    private = tmp_path / "coding/derived/stance_keys"
    model = private / "model" / TOPIC
    model.mkdir(parents=True)
    predictions = model / f"stance_{TOPIC}_tfidf_logreg.parquet"
    pq.write_table(pa.Table.from_pylist([{"user": user, "side": "insufficient", "evidence_ids": []}
                                        for user in range(2)]), predictions)
    write_json(model / "predictions.json", {"predictions_sha256": file_sha256(predictions),
               "pass2_manifest_sha256": file_sha256(manifest),
               "thresholds_sha256": file_sha256(project / "config/stance_thresholds.toml")})
    heldout = private / "heldout" / TOPIC
    heldout.mkdir(parents=True)
    write_json(heldout / "sample.json", {"rows": 1, "pass2_manifest_sha256": file_sha256(manifest)})
    (heldout / "harry_key.csv").write_text("display_id,user,side\nfixture,0,insufficient\n", encoding="utf-8")
    (heldout / "pre_adjudication.csv").write_text("display_id,harry,teammate\nfixture,A,A\n", encoding="utf-8")

    class Model:
        classes_ = np.array(["A", "B"])

        def predict_proba(self, texts):
            return np.array([[.9, .1] if "evidence 0" in text else [.1, .9] for text in texts])

    monkeypatch.setattr(sensitivity_inputs, "_frozen_model", lambda *args: (Model(), Thresholds(.2, .8)))
    source = require_analysis_inputs(TOPIC, project=project)
    rows = list(sensitivity_inputs.retained_rows(source))
    inputs = sensitivity_inputs.load_sensitivity_inputs(source, rows, project, None)
    assert {row["source_post_id"] for row in rows} == {50, 51}
    assert inputs.english_sources == {51}
    assert inputs.evidence == {0: 2, 1: 2}
    assert inputs.held_out == {0: ("insufficient", "A", "A")}
    assert inputs.probabilities == {0: .9, 1: .1}
    edges, broad_stance = inputs.broad
    assert any(row["layer"] == "repost" and row["target_post_id"] == 20 for row in edges)
    assert {row["side"] for row in broad_stance} == {"A", "B"}
    assert {post for row in broad_stance for post in row["evidence_ids"]} == set(reserved[:8])
    assert not list((tmp_path / "coding/derived/tmp").iterdir())


def test_private_omission_list_is_exclusive(tmp_path):
    path = tmp_path / "private/omissions.txt"
    _write_omission_accounts(path, [(0,), (12,)])
    assert path.read_text() == "0\n12\n"
    with pytest.raises(ValueError, match="private omission-account"):
        _write_omission_accounts(path, [(2,)])
    assert path.read_text() == "0\n12\n"
