"""Validate RQ2 with invented posts and controlled coder disagreements."""

from collections import Counter
from hashlib import sha1
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from . import rq2
from .cli import main
from .config import DataPaths
from .figure_output import save_figure
from .pass1_state import read_json, write_json
from .pass2_sheets import write_csv
from .pass2_tables import export_interfaces, text_populations
from .pass2_text import TOPICS, mask
from .rq2_stats import OUTCOMES

TOPIC = TOPICS[0]
POPULATIONS = (300, 75, 24, 150, 50, 12)
POSITION_PATTERNS = ("000111111234", "011111122334", "011122223344", "001111112334", "000000112334", "000000011234")
REACTIONS = ("Agreed. That schedule will help.", "No, the log shows the opposite.", "When do the pumps start?",
             "The maintenance crew also publishes a bulletin.", "Sure, whatever that means.")
ENDPOINTS = ((11, 21), (21, 11), (12, 22), (22, 12), (11, 12), (21, 22))
REPEATED_DRAWS = 2000


def fixture(paths):
    posts, actions, authored, truth = [], [], [], {}

    def post(post_id, user, text, *, available=True):
        row = len(posts) + 1
        text_hash = sha1(text.encode()).digest()
        posts.append({"post_id": post_id, "text_sha1": text_hash, "is_repost": False, "collision": False})
        authored.append({"post_id": post_id, "user_id": user, "text": text, "date": 202402011000,
                         "lang_eng": True, "in_window": True, "member_ordinal": 1, "row_in_member": row,
                         "available": available})

    def action(layer, source, target, actor, recipient):
        actions.append({"layer": layer, "source_post_id": source, "target_post_id": target, "actor": actor,
                        "target_author": recipient, "target_date": 202402011000, "stage": 5,
                        "time": 202402021000, "time_kind": "source_post" if layer == "repost" else "action",
                        "flags": []})

    pass1, pass2 = (paths.derived / name for name in ("pass1", "pass2"))
    (pass1 / "authored_text").mkdir(parents=True)
    pass2.mkdir()
    settings = SimpleNamespace(anchor_dictionary="strict", label_seed=20261130, evidence_percent=30, thresholds=(3,))
    with duckdb.connect() as db:
        db.execute("""CREATE MACRO study_hash(id, seed) AS md5_number_lower(concat(seed, ':', id));
                      CREATE MACRO usable_clock(clock) AS clock IS NOT NULL;""")
        db.execute(f"""CREATE MACRO topic_flags(text) AS
                      CASE WHEN starts_with(text, 'Water project') THEN {mask(TOPIC, 'strict')} ELSE 0 END;""")
        target_ids = iter(post_id for (post_id,) in db.execute(
            "SELECT i FROM range(10, 2000) r(i) WHERE study_hash(i, ?) % 100 >= 30 ORDER BY i",
            [settings.label_seed]).fetchall())
        rng = Random(87510)
        for cell, size, pattern, (actor, target) in zip(rq2.CELLS, POPULATIONS, POSITION_PATTERNS, ENDPOINTS, strict=True):
            layer = cell.split(":")[0]
            target_post, absent_post = next(target_ids), next(target_ids)
            target_text = "Water project: the pumps run from nine to noon. @@22445"
            post(target_post, target, target_text)
            post(absent_post, target, target_text, available=False)
            positions = ([int(symbol) for symbol in pattern] * size)[:size]
            rng.shuffle(positions)
            for index, pos in enumerate(positions):
                source = 10_000 + len(truth)
                missing = index % 8 == 0
                hostile = index % (4 if cell in rq2.CROSS_CELLS else 8) == 1
                hostility = "yes" if hostile else "unclear" if index % 13 == 0 else "no"
                text = f"{REACTIONS[pos]} @synthetic.example" + (" You are a fool." if hostile else "")
                post(source, actor, text)
                action(layer, source, absent_post if missing else target_post, actor, target)
                truth[layer, str(source)] = {
                    "cell": cell, "position": rq2.VARIABLES["position"][pos], "hostility": hostility,
                    "context_sufficient": "no" if missing or index % 17 == 0 else "yes",
                    "recovery_status": "missing" if missing else "recovered", "actor_text_status": "recovered",
                }

        evidence_id = db.execute("SELECT i FROM range(1, 10) r(i) WHERE study_hash(i, ?) % 100 < 30 ORDER BY i LIMIT 1",
                                 [settings.label_seed]).fetchall()[0][0]
        copy_id, copy_source, ordinary_source = (next(target_ids) for _ in range(3))
        evidence_text = "Water project: reserved planning notes."
        post(evidence_id, 21, evidence_text)
        post(copy_id, 21, evidence_text)
        post(copy_source, 11, evidence_text)
        post(ordinary_source, 11, "Ordinary invented reaction.")
        for original_or_copy in (evidence_id, copy_id):
            action("reply", ordinary_source + 20_000 + original_or_copy, original_or_copy, 11, 21)
        for original_or_copy in (evidence_id, copy_source):
            action("reply", original_or_copy, target_post, 21 if original_or_copy == evidence_id else 11, 22)
        action("repost", ordinary_source, target_post, 11, 22)
        action("reply", 99_999, target_post, 99, 22)
        authored_table = pa.Table.from_pylist(authored)
        db.register("authored", authored_table)
        db.register("post_index", pa.Table.from_pylist(posts))
        db.register("action_states", pa.Table.from_pylist(actions).set_column(
            list(actions[0]).index("flags"), "flags", pa.array([[]] * len(actions), type=pa.list_(pa.string()))))
        text_populations(db, settings, 202403050000)
        exclusions = db.execute("SELECT post_id, reserved FROM excluded_posts ORDER BY post_id").fetchall()
        retained = db.execute("SELECT source_post_id, target_post_id FROM retained").fetchall()
        if (dict(exclusions) != {evidence_id: True, copy_id: False, copy_source: False}
                or any(post_id in dict(exclusions) for row in retained for post_id in row)
                or len(retained) != len(truth) + 2):
            raise RuntimeError("Synthetic pass-2 evidence leakage check failed")
        interfaces = export_interfaces(db, pass2, TOPIC)

    chunk = pass1 / "authored_text/synthetic.parquet"
    pq.write_table(authored_table.filter(authored_table["available"]).drop(["available"]), chunk)
    write_json(pass1 / "pass1_manifest.json", {"scope": "full", "reuse_key": "synthetic-rq2", "member_ranges": {
        "synthetic": {"member_range": [1, 1], "files": {"authored_text": {"name": chunk.name,
                                                                         "bytes": chunk.stat().st_size}}},
    }})
    write_json(pass2 / "pass2_manifest.json", {"scope": "full", "source_directory": "pass1",
               "pass1_reuse_key": "synthetic-rq2", "private_output_bytes": {"interfaces": {
                   file.name: file.stat().st_size for file in interfaces}},
    })
    stance = rq2.stance_path(paths, TOPIC)
    stance.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([{"user": user, "side": side, "confidence": 1., "evidence_ids": [evidence_id]}
                                       for user, side in ((11, "A"), (12, "A"), (21, "B"), (22, "B"),
                                                          (99, "insufficient"))]), stance)
    return truth, {"reserved_post_ids": 1, "additional_exact_copy_ids": 2, "excluded_candidate_events": 4}


def complete_sheets(paths, truth):
    sheets, keys = rq2.directories(paths, TOPIC)
    manifest = read_json(keys / "sample.json")
    size = manifest["coders"]["teammate"]["rows"]
    changes = {variable: set(Random(1640 + index).sample(range(size), size // rate))
               for index, (variable, rate) in enumerate(zip(rq2.VARIABLES, (5, 8, 10), strict=True))}
    confusion = {variable: Counter() for variable in rq2.VARIABLES}
    for coder in rq2.CODERS:
        key = rq2._keys(keys, coder, manifest)
        rows = rq2._read_csv(sheets / f"{coder}.csv", rq2.SHEET_FIELDS)
        by_display = {item["display_id"]: truth[rq2._event(item)] for item in key}
        for index, row in enumerate(rows):
            if "@" in row["actor_text"] or "@" in row["target_text"]:
                raise RuntimeError("Synthetic sheet includes an identifiable mention")
            labels = by_display[row["display_id"]]
            if labels["recovery_status"] != row["recovery_status"]:
                raise RuntimeError("Synthetic target context recovery differs from the planted status")
            for variable, categories in rq2.VARIABLES.items():
                first = second = labels[variable]
                if coder == "teammate":
                    if index in changes[variable]:
                        second = categories[(categories.index(first) + 1) % len(categories)]
                    confusion[variable][first, second] += 1
                row[variable] = second
        write_csv(sheets / f"{coder}.completed.csv", rq2.SHEET_FIELDS, rows)
    expected = {}
    for variable, counts in confusion.items():
        categories = rq2.VARIABLES[variable]
        p = (size - len(changes[variable])) / size
        chance = sum(sum(counts[a, b] for b in categories) * sum(counts[b, a] for b in categories)
                     for a in categories) / size**2
        expected[variable] = {"raw_agreement": p, "cohens_kappa": (p - chance) / (1 - chance),
                              "confusion_matrix": [[counts[a, b] for b in categories] for a in categories]}
    return expected


def _population_rates(truth):
    rows = list(truth.values())
    pools = {cell: [row for row in rows if row["cell"] == cell] for cell in rq2.CELLS}
    pools.update(overall=rows, cross_side=[row for row in rows if row["cell"] in rq2.CROSS_CELLS],
                 within_side=[row for row in rows if row["cell"] in rq2.WITHIN_CELLS])
    rates = {group: {variable: {label: sum(row[variable] == label for row in items) / len(items)
                               for label in labels} for variable, labels in OUTCOMES.items()}
             for group, items in pools.items()}
    rates["cross_minus_within"] = {variable: {label: rates["cross_side"][variable][label]
                                              - rates["within_side"][variable][label] for label in labels}
                                    for variable, labels in OUTCOMES.items()}
    return rates


def _validate(report, expected, rates):
    for variable, planted in expected.items():
        measured = report["agreement"][variable]
        kappa = measured["cohens_kappa"]["estimate"]
        if (measured["confusion_matrix"] != planted["confusion_matrix"]
                or abs(measured["raw_agreement"]["estimate"] - planted["raw_agreement"]) > 1e-12
                or (kappa is not None and abs(kappa - planted["cohens_kappa"]) > 1e-12)):
            raise RuntimeError(f"Synthetic {variable} agreement differs from the controlled disagreement pattern")
    estimates = report["estimates"]
    for cell, population in zip(rq2.CELLS, POPULATIONS, strict=True):
        if report["sampling"][cell]["population"] != population:
            raise RuntimeError(f"Synthetic eligible population differs for {cell}")
    checks = {}
    for group, variables in rates.items():
        observed = estimates["by_cell"][group] if group in rq2.CELLS else estimates[group]
        comparisons = [(variable, label, observed[variable][label], rate)
                       for variable, categories in variables.items() for label, rate in categories.items()]
        missed = [f"{variable}/{label}" for variable, label, item, rate in comparisons
                  if not item["ci_95"][0] - 1e-12 <= rate <= item["ci_95"][1] + 1e-12]
        checks[group] = {"maximum_absolute_error": max(abs(item["estimate"] - rate) for _, _, item, rate in comparisons),
                         "planted_rates_in_95_intervals": len(comparisons) - len(missed),
                         "compared_rates": len(comparisons), "outside_95_intervals": missed}
    return checks


def _repeated_sampling(truth, sampling, rates):
    """Check recovery across repeated SRS draws from the planted finite cell populations."""
    rng = np.random.default_rng(128010)
    groups = {"overall": rq2.CELLS, "cross_side": rq2.CROSS_CELLS, "within_side": rq2.WITHIN_CELLS}
    groups |= {cell: (cell,) for cell in rq2.CELLS}
    errors = dict.fromkeys(rates, 0.)
    for variable, labels in OUTCOMES.items():
        totals = {}
        for cell in rq2.CELLS:
            population = Counter(row[variable] for row in truth.values() if row["cell"] == cell)
            spec = sampling[cell]
            draws = rng.multivariate_hypergeometric([population[label] for label in labels], spec["drawn"],
                                                   size=REPEATED_DRAWS)
            totals[cell] = draws / spec["inclusion_probability"]
        means = {group: sum(totals[cell].mean(axis=0) for cell in cells)
                 / sum(sampling[cell]["population"] for cell in cells) for group, cells in groups.items()}
        means["cross_minus_within"] = means["cross_side"] - means["within_side"]
        for group, mean in means.items():
            errors[group] = max(errors[group], max(abs(mean[i] - rates[group][variable][label])
                                                   for i, label in enumerate(labels)))
    maximum = max(errors.values())
    if maximum > .005:
        raise RuntimeError(f"Synthetic repeated-draw mean exceeds the planted rate tolerance ({maximum:.4f})")
    return {"draws": REPEATED_DRAWS, "maximum_absolute_mean_error": float(maximum),
            "maximum_absolute_mean_error_by_group": {group: float(error) for group, error in errors.items()}}


def _figure(path, output, *, real=False):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    saved = read_json(path)
    report = saved if real else saved["evaluation"]
    labels = list(rq2.VARIABLES["position"])
    y = list(range(len(labels)))
    fig, axis = plt.subplots(figsize=(8, 4.6), layout="constrained")
    for group, shift, color, name in (("cross_side", -.16, "#276087", "Cross-side"),
                                       ("within_side", .16, "#a55024", "Within-side")):
        estimates = report["estimates"][group]["position"]
        available = [label for label in labels if estimates[label]["ci_95"] is not None]
        positions = [labels.index(label) + shift for label in available]
        rates = [100 * estimates[label]["estimate"] for label in available]
        axis.hlines(positions, [100 * estimates[label]["ci_95"][0] for label in available],
                    [100 * estimates[label]["ci_95"][1] for label in available], color=color, alpha=.65)
        axis.scatter(rates, positions, color=color, label=name, zorder=3)
        if not real:
            planted = saved["planted_rates"][group]["position"]
            axis.scatter([100 * planted[label] for label in available], positions, marker="|", color="#222222",
                         s=95, zorder=4, label="Planted rate" if shift < 0 else None)
    axis.set(yticks=y, yticklabels=[label.replace("/", " / ") for label in labels], xlim=(0, 100),
             xlabel="Share of events (%)",
             title=("RQ2 position estimates and 95% intervals" if real else
                    "Synthetic RQ2 position estimates and 95% intervals"))
    axis.invert_yaxis()
    axis.grid(axis="x", alpha=.2)
    axis.spines[["top", "right"]].set_visible(False)
    axis.legend(loc="lower right", frameon=False)
    save_figure(fig, output, dpi=180)
    plt.close(fig)


def run_synthetic(project):
    results = {}
    for mode in ("all", "half"):
        with TemporaryDirectory(prefix="wtad-rq2-synthetic-") as scratch:
            root = Path(scratch)
            paths = DataPaths(root)
            synthetic_project = root / "invented-project"
            synthetic_project.mkdir()
            (synthetic_project / "analysis_plan.md").write_text(
                f"# Invented plan\n\nFROZEN 2026-12-06\nG2 PRIMARY {TOPIC} 2026-12-08\n", encoding="utf-8")
            truth, exclusions = fixture(paths)
            with (patch.object(rq2, "PROJECT_ROOT", synthetic_project),
                  patch.dict("os.environ", WTAD_DATA_ROOT=str(root), WTAD_CODING_ROOT=str(root))):
                topic_args = [] if mode == "all" else ["--topic", TOPIC]
                main(["rq2-sheets", *topic_args, "--teammate", mode])
                planted = complete_sheets(paths, truth)
                main(["rq2-eval", *topic_args])
                report = read_json(rq2.directories(paths, TOPIC)[1] / "evaluation.json")
            rates = _population_rates(truth)
            checks = _validate(report, planted, rates)
            results[mode] = {"evaluation": report, "planted_agreement": planted}
    if results["all"]["evaluation"]["estimates"] != results["half"]["evaluation"]["estimates"]:
        raise RuntimeError("Synthetic primary estimates changed with the teammate allocation")
    result = {"scope": "synthetic only", **results["all"], "half_mode": {
        "paired_rows": results["half"]["evaluation"]["paired_rows"],
        "agreement": results["half"]["evaluation"]["agreement"],
        "planted_agreement": results["half"]["planted_agreement"],
    }, "planted_rates": rates, "rate_recovery": checks, "pass2_exclusions": exclusions,
        "repeated_sampling": _repeated_sampling(truth, results["all"]["evaluation"]["sampling"], rates)}
    path = project / "results/rq2_synthetic.json"
    figure = project / "figures/rq2_synthetic.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, result)
    _figure(path, figure)
    for variable, entry in result["evaluation"]["agreement"].items():
        kappa = entry["cohens_kappa"]["estimate"]
        summary = f"kappa {kappa:.4f}" if kappa is not None else "kappa suppressed by the category-count rule"
        print(f"{variable}: raw agreement {entry['raw_agreement']['estimate']:.4f}, {summary}")
    print("Maximum absolute error (percentage points): " + ", ".join(
        f"{group}={100 * checks[group]['maximum_absolute_error']:.2f}"
        for group in ("overall", "cross_side", "within_side", "cross_minus_within")))
    repeated = result["repeated_sampling"]
    print(f"Across {repeated['draws']} repeated draws, maximum absolute mean error: "
          f"{100 * repeated['maximum_absolute_mean_error']:.2f} percentage points")
    print(path)
    print(figure)
