"""End-to-end stance checks with invented authors, statements and coder labels."""

import csv
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

from .cli import main
from .config import DataPaths
from .pass1_state import read_json, write_json
from .pass2_sheets import write_csv
from .pass2_text import TOPICS
from .coding_roster import CODERS, assignments, inbox, load_roster, sheet_name
from .rq1 import LAYERS
from .stance_eval import DEV_RELIABILITY_STAGE, LABELS, evaluate_labels
from .stance_model import METHOD
from .stance_sheets import SHEET_FIELDS, directories, sample_keys

MAIN_TOPIC = TOPICS[0]
TEXTS = {
    "israel_palestine": {
        "A": ("Ceasefire now in Gaza. End the bombardment so families can get to safety.",
              "I want the fighting to stop now in Gaza. Give civilians an immediate ceasefire.",
              "Gaza needs a truce today. End the bombardment and protect civilians."),
        "B": ("No ceasefire in Gaza. Keep fighting until an agreement can be enforced.",
              "I reject an immediate ceasefire in Gaza. Continue the military operation for now.",
              "A truce in Gaza should wait. Continue the military operation until a deal is secured."),
        "mixed": ("I want to end the bombardment in Gaza and I also want the operation to continue. I am undecided.",),
        "neutral": ("The Gaza proposal lists an immediate ceasefire and a later truce as two options.",),
        "insufficient": ("The Gaza proposal is on page twelve.",),
    },
    "russia_ukraine": {
        "A": ("Keep sending military aid to Ukraine. The next equipment shipment should go ahead.",
              "Continue military aid to Ukraine to keep its air defenses supplied.",
              "Ukraine needs foreign military equipment. Approve the next defense package."),
        "B": ("Stop sending weapons to Ukraine. Vote down the military aid package.",
              "End military aid to Ukraine. The foreign weapons deliveries should stop today.",
              "Cancel the Ukraine weapons shipments. It is time to end foreign military support."),
        "mixed": ("I see reasons to continue military aid to Ukraine and reasons to stop sending weapons. I am undecided.",),
        "neutral": ("Two Ukraine proposals place different dates on the military aid shipments.",),
        "insufficient": ("Ukraine is on the agenda at noon.",),
    },
}


def make_outputs(paths, size=580):
    """Write miniature pass-2 and linked pass-1 interfaces using the published physical columns."""
    pass1 = paths.derived / "pass1"
    pass2 = paths.derived / "pass2"
    (pass1 / "authored_text").mkdir(parents=True)
    pass2.mkdir()
    statements, truth, authored, sizes = {}, {}, [], {}
    rng = Random(91206)
    for topic_number, topic in enumerate(TOPICS):
        users = []
        for index in range(1, size + 1):
            user = topic_number * 10_000 + index
            label = rng.choices(tuple(TEXTS[topic]), weights=(39, 37, 8, 8, 8))[0]
            truth[user] = label
            counts = [1, 3, 4, 5, 6, 8, 16] if index % 17 == 0 else [3, 4, 5, 6, 8, 16]
            count = rng.choice(counts)
            ids = []
            for j in range(count):
                post = user * 100 + j
                ids.append(post)
                statements[post] = label
                text = rng.choice(TEXTS[topic][label])
                authored.append(dict(post_id=post, user_id=user, date=202402010900, lang_eng=True,
                                     in_window=True, text=text, member_ordinal=0, row_in_member=len(authored)))
            # Include off-sample text and an exact duplicate to exercise source filtering.
            authored.append(authored[-1] | {"post_id": user * 100 + 99, "text": "Unreserved synthetic text.",
                                           "row_in_member": len(authored)})
            users.append({"user": user, "authored_topical_posts": count + rng.randrange(0, 25),
                          "evidence_posts": count, "evidence_post_ids": ids[::-1]})
        user_file = pass2 / f"users_{topic}.parquet"
        pq.write_table(pa.Table.from_pylist(users), user_file)
        sizes[user_file.name] = user_file.stat().st_size
    authored.append(next(row for row in authored if row["post_id"] == 100) | {"row_in_member": len(authored)})
    chunk = pass1 / "authored_text" / "synthetic.parquet"
    pq.write_table(pa.Table.from_pylist(authored), chunk)
    write_json(pass1 / "pass1_manifest.json",
               {"scope": "full", "reuse_key": "synthetic", "member_ranges": {"0": {"member_range": [0, 1],
                "files": {"authored_text": {"name": chunk.name, "bytes": chunk.stat().st_size}}}}})
    write_json(pass2 / "pass2_manifest.json", {"scope": "full", "source_directory": "pass1", "primary_k": 3,
                                             "pass1_reuse_key": "synthetic",
                                             "private_output_bytes": {"interfaces": sizes}})
    return truth, statements


def complete(paths, stage, topic, coder, label, *, roster=None):
    person = assignments(stage, load_roster() if roster is None else roster)[coder]
    name = sheet_name(person, stage, topic)
    sheets, _ = directories(paths, stage, topic)
    keys = {row["display_id"]: row for row in sample_keys(paths, stage, topic, coder)}
    with (sheets / name).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        row["label"] = label(keys[row["display_id"]])
    folder = inbox(paths, person)
    folder.mkdir(parents=True, exist_ok=True)
    write_csv(folder / name, SHEET_FIELDS, rows[::-1])


def run_synthetic():
    """Run the same commands intended for private data against a temporary synthetic root."""
    with TemporaryDirectory(prefix="wtad-stance-synthetic-") as temporary:
        paths = DataPaths(Path(temporary))
        with patch.dict("os.environ", WTAD_DATA_ROOT=str(paths.root), WTAD_CODING_ROOT=str(paths.root)):
            truth, statements = make_outputs(paths)
            by_side = {side: [user for user, label in truth.items() if user < 10_000 and user % 17 and label == side]
                       for side in ("A", "B")}
            # B is smaller in the common cohort and larger over all linked accounts.
            common = by_side["A"][:145] + by_side["B"][:125]
            pass2 = paths.derived / "pass2"
            edges = pass2 / f"interactions_{MAIN_TOPIC}.parquet"
            pq.write_table(pa.Table.from_pylist([
                {"actor": user, "target_author": common[i - 1], "target_post_id": common[i - 1] * 100, "layer": layer}
                for layer in LAYERS for i, user in enumerate(common)
            ] + [
                {"actor": user, "target_author": common[0], "target_post_id": common[0] * 100, "layer": "reply"}
                for user in by_side["B"][125:165]
            ]), edges)
            manifest = read_json(pass2 / "pass2_manifest.json")
            manifest["private_output_bytes"]["interfaces"][edges.name] = edges.stat().st_size
            write_json(pass2 / "pass2_manifest.json", manifest)
            main(["stance-sheets", "--stage", "pilot"])
            for topic in TOPICS:
                keys = sample_keys(paths, "pilot", topic, CODERS[0])
                # Swap up to two statements in each direction, preserving the pilot coder's marginals.
                post_labels = {json.loads(row["evidence_ids"])[0]: statements[json.loads(row["evidence_ids"])[0]]
                               for row in keys}
                swapped = {post for side in ("A", "B") for post in
                           sorted(post for post, label in post_labels.items() if label == side)[:2]}
                for coder in CODERS:
                    def pilot_label(row):
                        post = json.loads(row["evidence_ids"])[0]
                        label = statements[post]
                        return {"A": "B", "B": "A"}[label] if coder == CODERS[1] and post in swapped else label

                    complete(paths, "pilot", topic, coder, pilot_label)
                main(["stance-eval", "--stage", "pilot", "--topic", topic])
            main(["stance-sheets", "--stage", "dev"])
            for topic in TOPICS:
                complete(paths, "dev", topic, CODERS[0], lambda row: truth[int(row["user"])])
                complete(paths, DEV_RELIABILITY_STAGE, topic, CODERS[0], lambda row: truth[int(row["user"])])
                complete(paths, DEV_RELIABILITY_STAGE, topic, CODERS[1], lambda row: truth[int(row["user"])])
                main(["stance-eval", "--stage", "dev", "--topic", topic])
                main(["stance-fit", "--topic", topic])
            model_dir = paths.derived / "stance_keys" / "model"
            frozen = paths.root / "synthetic_frozen.toml"
            frozen.write_text("\n".join((model_dir / topic / "threshold_proposal.toml").read_text(encoding="utf-8")
                                        for topic in TOPICS).replace('"proposed"', '"frozen"'), encoding="utf-8")
            # A later edit to a return must leave the archived development labels intact.
            complete(paths, DEV_RELIABILITY_STAGE, MAIN_TOPIC, CODERS[0], lambda row: "neutral")
            feasibility = paths.root / "synthetic_feasibility.json"
            write_json(feasibility, {"topic": MAIN_TOPIC, "predicted_minority_side": "B", "predicted_minority_accounts": 125,
                                     "matched_target_posts": 280, "primary_interval_half_width_percentage_points": 4.2})
            main(["stance-predict", "--topic", MAIN_TOPIC, "--thresholds", str(frozen)])
            assert not directories(paths, "heldout", MAIN_TOPIC)[0].exists()
            from .stance_sheets import Settings
            from .stance_workflow import evaluate_gate

            evaluate_gate(paths, MAIN_TOPIC, feasibility, Settings.load())
            main(["stance-sheets", "--stage", "heldout", "--topic", MAIN_TOPIC, "--thresholds", str(frozen)])
            for coder in CODERS:
                def user_label(row):
                    user = int(row["user"])
                    label = truth[user]
                    return "insufficient" if coder == CODERS[1] and user % 23 == 0 else label

                complete(paths, "heldout", MAIN_TOPIC, coder, user_label)
            main(["stance-eval", "--stage", "heldout", "--topic", MAIN_TOPIC])

        keys = sample_keys(paths, "heldout", MAIN_TOPIC, CODERS[0])
        second = sample_keys(paths, "heldout", MAIN_TOPIC, CODERS[1])
        _, directory = directories(paths, "heldout", MAIN_TOPIC)
        predictions = pq.read_table(model_dir / MAIN_TOPIC / f"stance_{MAIN_TOPIC}_{METHOD}.parquet")
        sample = read_json(directory / "sample.json")
        heldout = read_json(directory / "evaluation.json")
        development = {row["user"] for topic in TOPICS for stage in ("dev", DEV_RELIABILITY_STAGE)
                       for row in sample_keys(paths, stage, topic, CODERS[0])}
        dev_first, dev_second = (sample_keys(paths, DEV_RELIABILITY_STAGE, MAIN_TOPIC, coder) for coder in CODERS)
        _, reliability_dir = directories(paths, DEV_RELIABILITY_STAGE, MAIN_TOPIC)
        dev_sample = read_json(reliability_dir / "sample.json")
        gate = read_json(reliability_dir / "gate_g2.json")
        first_order = [row["user"] for row in keys]
        second_order = [row["user"] for row in second]
        binary = [row for row in keys if truth[int(row["user"])] in ("A", "B")]
        correct = sum(row["side"] == truth[int(row["user"])] for row in binary)
        binary_weights = sum(1 / float(row["inclusion_probability"]) for row in binary)
        correct_weights = sum(1 / float(row["inclusion_probability"]) for row in binary
                              if row["side"] == truth[int(row["user"])])
        reference, second_coder = [], []
        for i, label in enumerate(LABELS):
            reference.extend([label] * 10)
            next_label = LABELS[(i + 1) % len(LABELS)]
            second_coder.extend([label] * 8 + [next_label] * 2)
        controlled = evaluate_labels(reference, second_coder)
        assessment = heldout["classifier"][CODERS[0]]["inverse_probability_weighted"]
        agreement = heldout["agreement"]
        primary = agreement["primary"]
        subset = sample["coder_b_subset"]
        planted = [truth[int(row["user"])] for row in keys]
        mapped = [label if label in ("A", "B") else "insufficient" for label in planted]
        # A balanced table with eight agreements per category gives p_o=.8 and p_e=.2.
        result = {
            "synthetic_only": True, "topic": MAIN_TOPIC, "interface_users": len(predictions),
            "interface_columns": predictions.column_names,
            "heldout_users": len(keys), "planted_binary_correct": correct, "planted_binary_users": len(binary),
            "planted_binary_accuracy": correct / len(binary),
            "planted_binary_accuracy_ipw": correct_weights / binary_weights,
            "correct_after_mapping_nonbinary_to_insufficient": sum(
                row["side"] == label for row, label in zip(keys, mapped, strict=True)),
            "classifier_weighted_coverage": assessment["coverage"]["predicted"],
            "weighted_binary_majority_baseline": assessment["majority_baseline"]["binary_reference_only"],
            "heldout_kappa": agreement[primary]["cohens_kappa"],
            "heldout_collapsed_kappa": agreement["collapsed"][primary]["cohens_kappa"],
            "heldout_unweighted_kappa": agreement["unweighted"]["cohens_kappa"],
            "controlled_agreement": controlled["raw_agreement"]["estimate"],
            "controlled_kappa": controlled["cohens_kappa"], "controlled_expected_kappa": 0.75,
            "design_checks": {
                "heldout_disjoint_from_development": development.isdisjoint(first_order),
                "independent_development_copies": (
                    {row["user"] for row in dev_first} == {row["user"] for row in dev_second}
                    and [row["user"] for row in dev_first] != [row["user"] for row in dev_second]
                    and {row["display_id"] for row in dev_first}.isdisjoint(row["display_id"] for row in dev_second)),
                "heldout_half_separate_orders": (len(second_order) == (len(first_order) + 1) // 2
                                                  and set(second_order) < set(first_order)
                                                  and [user for user in first_order if user in set(second_order)]
                                                  != second_order),
                "heldout_minority_strata_fully_paired": (
                    subset["predicted_minority_sides"] == ["B"] and not subset["priority_overflow"]
                    and {row["user"] for row in keys if row["side"] == "B"} <= set(second_order)),
                "coder_display_ids_disjoint": {row["display_id"] for row in keys}.isdisjoint(
                    row["display_id"] for row in second),
                "probabilities_match_stratum_draws": all(
                    float(row["inclusion_probability"]) == sample["strata"][row["stratum"]]["drawn"]
                    / sample["strata"][row["stratum"]]["population"] for row in keys),
            },
            "heldout_strata": sample["strata"], "heldout_cap": sample["cap_in_sample"],
            "development_reliability_users": dev_sample["rows"],
            "development_reliability_posts_shown": dev_sample["posts_shown"],
            "gate_qualifies": gate["qualifies"],
            "gate_minority_precision": gate["criteria"]["development_minority_precision"]["by_side"]["B"],
            "gate_verified_so_far": gate["verified_so_far"]["B"],
        }
        print("Synthetic summary")
        print(json.dumps(result, indent=2))
        return result
