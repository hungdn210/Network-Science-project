import re

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from wtad import cli
from wtad.config import PROJECT_ROOT
from wtad.network_description import _ccdf, _summarize
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.pass2_tables import export_interfaces
from wtad.pass2_text import TOPICS
from wtad.report_checker import check_report
from wtad.results_manifest import write_manifest
from wtad.rq1 import LAYERS
from wtad.submission import _public_artifacts, check_public_text


@pytest.fixture
def retained(tmp_path, monkeypatch):
    project = tmp_path / "project"
    (project / "config").mkdir(parents=True)
    (project / "config/pass2.toml").write_text("primary_threshold = 3\n", encoding="utf-8")
    data = tmp_path / "data"
    directory = data / "derived/pass2"
    directory.mkdir(parents=True)
    monkeypatch.setenv("WTAD_DATA_ROOT", str(data))
    monkeypatch.setattr(cli, "PROJECT_ROOT", project)

    # Account 6 falls below k. Account 7 has no eligible repost or quote.
    # Account 5 qualifies through its reply to 7 but goes inactive in reply after induction.
    pairs = {
        "reply": [(0, 1)] * 3 + [(1, 0), (2, 1), (3, 4), (3, 4), (4, 4), (5, 7)],
        "repost": [(0, 1), (1, 2), (1, 2), (2, 3), (4, 5), (5, 4)],
        "quote": [(0, 1), (2, 1), (3, 4), (4, 5), (5, 0), (5, 0)],
    }
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE retained(topic VARCHAR, actor BIGINT, target_author BIGINT, layer VARCHAR,
                target_post_id BIGINT, time BIGINT, time_kind VARCHAR, flags VARCHAR[],
                source_post_id BIGINT, late_target BOOLEAN);
            CREATE TABLE evidence_counts(topic VARCHAR, user_id BIGINT, evidence_posts BIGINT, evidence_post_ids BIGINT[]);
            CREATE TABLE english(user_id BIGINT);
            CREATE TABLE topical_posts(topic VARCHAR, user_id BIGINT);
        """)
        for topic in TOPICS:
            for layer_index, (layer, arcs) in enumerate(pairs.items(), 1):
                db.executemany("INSERT INTO retained VALUES (?, ?, ?, ?, ?, 202312010900, 'authored', [], ?, false)",
                               [(topic, actor, target, layer, target + 100, source)
                                for source, (actor, target) in enumerate([*arcs, (6, 0)], 1000 * layer_index)])
            db.executemany("INSERT INTO evidence_counts VALUES (?, ?, ?, ?)",
                           [(topic, user, count, list(range(user * 10, user * 10 + count)))
                            for user, count in enumerate((3, 3, 3, 3, 3, 3, 2, 3))])
            export_interfaces(db, directory, topic)
    write_json(directory / "pass2_manifest.json", {
        "scope": "full", "source_directory": "pass1", "anchor_dictionary": "strict",
        "primary_k": 3, "pass1_reuse_key": "1" * 64,
        "private_output_bytes": {"interfaces": {path.name: path.stat().st_size for path in directory.glob("*.parquet")}},
    })
    return project, directory


def test_network_description_metrics_figures_and_report(retained, tmp_path):
    project, _ = retained
    for topic in TOPICS:
        assert cli.main(["network-description", "--topic", topic]) == 0
    assert not (project / "results/MANIFEST.json").exists()
    entries = write_manifest(project)
    artifacts = dict(_public_artifacts(project))
    assert artifacts.keys() == {"results/MANIFEST.json", *entries}
    for name, contents in artifacts.items():
        if name.endswith(".json"):
            check_public_text(name, contents)

    def degree(mean, median, max_degree, frequencies):
        return {"mean": mean, "median": median, "max": max_degree, "frequency": frequencies}

    expected = {
        "reply": {
            "active_accounts": 5, "directed_pairs": 4, "events": 7, "reciprocity": 2 / 4,
            "largest_weak_component_share": 3 / 5, "cross_layer_pair_share": 3 / 4,
            "in_degree": degree(7 / 5, 1, 4, {"0": 2, "1": 1, "2": 1, "4": 1}),
            "out_degree": degree(7 / 5, 1, 3, {"0": 1, "1": 2, "2": 1, "3": 1}),
        },
        "repost": {
            "active_accounts": 6, "directed_pairs": 5, "events": 6, "reciprocity": 2 / 5,
            "largest_weak_component_share": 4 / 6, "cross_layer_pair_share": 2 / 5,
            "in_degree": degree(1, 1, 2, {"0": 1, "1": 4, "2": 1}),
            "out_degree": degree(1, 1, 2, {"0": 1, "1": 4, "2": 1}),
        },
        "quote": {
            "active_accounts": 6, "directed_pairs": 5, "events": 6, "reciprocity": 0,
            "largest_weak_component_share": 1, "cross_layer_pair_share": 4 / 5,
            "in_degree": degree(1, 1, 2, {"0": 2, "1": 2, "2": 2}),
            "out_degree": degree(1, 1, 2, {"0": 1, "1": 4, "2": 1}),
        },
    }
    for topic in TOPICS:
        result = f"results/network_description_{topic}.json"
        public = read_json(project / result)
        assert set(public) == {"topic", "primary_k", "common_cohort_accounts", "layers",
                               "pooled_cross_layer_pair_share", "generation"}
        assert public["topic"] == topic and public["primary_k"] == 3
        assert public["common_cohort_accounts"] == 6 and public["pooled_cross_layer_pair_share"] == 4 / 9
        assert public["layers"] == expected
        assert _ccdf(public["layers"]["reply"]["in_degree"]["frequency"]) == ([1, 2, 3, 4], [.6, .4, .2, .2])
        for extension, signature in (("png", b"\x89PNG"), ("pdf", b"%PDF-")):
            name = f"figures/network_degree_{topic}.{extension}"
            assert (project / name).read_bytes().startswith(signature)
            assert entries[name]["sha256"] == file_sha256(project / name)
            assert entries[name]["figure_inputs"] == {result: entries[result]["sha256"]}
            assert entries[name]["generating_command"] == f"python -m wtad network-description --topic {topic}"

    data = (PROJECT_ROOT / "report/draft/data.md").read_text(encoding="utf-8")
    section = data[data.index("## The three interaction networks"):data.index("## Follow coverage")]
    assert {len(re.split(r"(?<!\\)\|", line)) for line in section.splitlines() if line.startswith("|")} == {12}
    source, rendered = tmp_path / "network.md", tmp_path / "filled.md"
    source.write_text(section, encoding="utf-8")
    checked, issues = check_report(source, project, render_to=rendered)
    assert checked == 75 and not issues
    output = rendered.read_text(encoding="utf-8")
    assert "| Israel–Palestine | Reply | 5 | 4 | 7 | 0.500 | 0.600 | 0.750 |" in output
    assert "{{res:" not in output


def test_empty_network_metrics():
    layers, overlap = _summarize(dict.fromkeys(LAYERS, ()))
    assert overlap is None and set(layers) == set(LAYERS)
    for layer in layers.values():
        assert layer["active_accounts"] == layer["directed_pairs"] == layer["events"] == 0
        assert layer["reciprocity"] is layer["largest_weak_component_share"] is layer["cross_layer_pair_share"] is None
        for direction in ("in_degree", "out_degree"):
            assert layer[direction] == {"mean": None, "median": None, "max": None, "frequency": {}}
            assert _ccdf(layer[direction]["frequency"]) == ([], [])


@pytest.mark.parametrize(("interface", "field"), [
    ("users", "side"),
    ("interactions", "prediction"),
    ("users", "stance_sheet"),
    ("manifest", "stance_keys.parquet"),
])
def test_network_description_fails_closed_on_stance_inputs(retained, monkeypatch, capsys, interface, field):
    project, directory = retained
    topic = TOPICS[0]
    manifest_path = directory / "pass2_manifest.json"
    manifest = read_json(manifest_path)
    interfaces = manifest["private_output_bytes"]["interfaces"]
    if interface == "manifest":
        interfaces[field] = 123
    else:
        path = directory / f"{interface}_{topic}.parquet"
        table = pq.read_table(path)
        if field == "stance_sheet":
            table = table.replace_schema_metadata({field: "private-fixture"})
        else:
            table = table.append_column(field, pa.array(["private-fixture"] * len(table)))
        pq.write_table(table, path)
        interfaces[path.name] = path.stat().st_size
    write_json(manifest_path, manifest)

    def reject_row_read(*args, **kwargs):
        pytest.fail("The command read rows before rejecting the contaminated input")

    monkeypatch.setattr(pq.ParquetFile, "iter_batches", reject_row_read)
    with pytest.raises(SystemExit) as failure:
        cli.main(["network-description", "--topic", topic])
    assert failure.value.code == 1
    output = capsys.readouterr()
    assert not output.out and "allowed non-stance schema" in output.err and "private-fixture" not in output.err
    assert not (project / "results").exists()
    assert not (project / "figures").exists()
