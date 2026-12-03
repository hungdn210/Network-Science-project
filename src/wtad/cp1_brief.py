"""Build the CP1 handout from published aggregate JSON files."""

from pathlib import Path

from .pass1_state import read_json

TOPICS = {"israel_palestine": "Israel–Palestine", "russia_ukraine": "Russia–Ukraine"}
LAYERS = ("reply", "quote", "repost")
STAGES = (
    ("Raw candidates", "raw_candidates"),
    ("Valid targets", "valid_targets"),
    ("After self-edge removal", "self_edges_removed"),
    ("After ID cleanup", "duplicates_removed"),
    ("Usable dates + target English", "usable_date_and_language"),
    ("Strict target match", "topic_match"),
    ("After evidence exclusions", "after_evidence_exclusion"),
    ("Both endpoints meet k = 3", "both_endpoints_with_evidence"),
    ("Common cohort, k = 3", "common_cohort_events"),
    ("Distinct directed pairs, k = 3", "unique_ordered_pairs"),
)
PENDING = "**PENDING**"
PASS2_NAMES = (*(f"attrition_v0_{topic}" for topic in TOPICS), "deciding_number_v0", "pass2_diagnostics_v0")
PASS2_RUN_FIELDS = ("version", "scope", "source_directory", "pass1_reuse_key", "input_members", "input_rows",
                    "anchor_dictionary", "primary_k", "label_split_seed", "archive_window", "provenance")


def _load(results: Path, name: str) -> dict | None:
    try:
        return read_json(results / f"{name}.json")
    except FileNotFoundError:
        return None


def _pass2(results, scope, pass1):
    reports = {name: _load(results, name) for name in PASS2_NAMES}
    unavailable = [name for name, report in reports.items() if report is None or report["scope"] != scope]
    if unavailable:
        return None, "Awaiting " + ", ".join(f"{name}.json ({scope})" for name in unavailable)
    reference = reports["pass2_diagnostics_v0"]
    if any(any(report[field] != reference[field] for field in PASS2_RUN_FIELDS) for report in reports.values()):
        return None, "The pass-2 aggregate files do not describe the same run"
    if pass1 is None or (reference["source_directory"], reference["input_rows"]) != (
        pass1["source_directory"], pass1["table_row_counts"]
    ):
        return None, "Awaiting the matching pass-1 reconciliation"
    if reference["primary_k"] != 3 or reference["anchor_dictionary"] != "strict":
        return None, "Awaiting pass-2 aggregates with strict dictionary v0 and primary k = 3"
    return reports, None


def _reconciliation(summary):
    if summary is None:
        return PENDING
    posts = summary["posts"]
    csv = summary["interactions"]
    invalid = summary["invalid_rows"]["rows"]
    collisions = summary["id_space"]["ids_with_different_content"]
    headline = (f"{posts['rows']:,} valid post rows, {posts['members']:,} timelines, {invalid:,} invalid rows, "
                f"{collisions:,} content-collision IDs. Compared {csv['comparable_csv_rows']:,} CSV and "
                f"{csv['rows_passing_publisher_gate']:,} qualifying archive rows")
    differences = csv["projected_row_multiset_difference"]
    if differences is not None:
        headline += (f" ({differences['csv_only_rows']:,} CSV-only, "
                     f"{differences['jsonl_only_rows']:,} archive-only occurrences)")
    return headline + "."


def _join_validity(reports):
    if reports is None:
        return PENDING
    diagnostics = reports["pass2_diagnostics_v0"]
    rates = []
    mismatches = 0
    for layer in LAYERS:
        overall = diagnostics["target_resolution"][layer]["overall"]
        rate = overall["resolved_rate"]
        rates.append(f"{layer} " + (f"{rate:.2%}" if rate is not None else "n/a"))
        mismatches += overall["author_mismatch"]
    hashes = diagnostics["repost_text_check"]["overall"]
    return (f"Overall target resolution ({', '.join(rates)}). Author mismatches = {mismatches:,}. "
            f"Repost text hashes matched in {hashes['match']:,} of {hashes['comparable_pairs']:,} comparable pairs.")


def _coverage(audit):
    if audit is None or audit["scope"] != "full":
        return PENDING
    counts = audit["csv_reconciliation"]
    missing = counts["csv_only"]
    if missing == 0:
        return "Every CSV occurrence matched a post-archive occurrence."
    accounts = audit["accounts"]
    return (f"Of {missing:,} CSV-only occurrences ({missing / counts['csv']:.3%}), "
            f"{accounts['missing_rows_absent_users'] / missing:.2%} came from {accounts['absent_users']:,} "
            "accounts missing from the archive. Loss could be one-sided because their stances are unknown.")


def _attrition(reports, pass1):
    rows = ["| Stage | I–P reply | I–P quote | I–P repost | R–U reply | R–U quote | R–U repost |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    counts = []
    if reports is not None:
        for topic in TOPICS:
            data = reports[f"attrition_v0_{topic}"]
            counts.append(data["stages_1_to_6"] | data["stages_7_to_9_by_k"]["3"]
                          | {"after_evidence_exclusion": data["after_evidence_exclusion"]})
    for label, key in STAGES:
        if counts:
            cells = [f"{topic[key][layer]['events']:,}" for topic in counts for layer in LAYERS]
        elif pass1 is not None and key == "raw_candidates":
            cells = [f"{pass1['actions_by_layer'][layer]['actions']:,}" for layer in LAYERS] * len(TOPICS)
        else:
            cells = [PENDING] * (len(TOPICS) * len(LAYERS))
        rows.append("| " + " | ".join([label, *cells]) + " |")
    return rows


def _deciding(reports):
    rows = ["| Topic | Both | Actors only | Both, early | Actors only, early |",
            "| --- | ---: | ---: | ---: | ---: |"]
    for topic, label in TOPICS.items():
        cells = [PENDING] * 4
        if reports is not None:
            by_k = reports["deciding_number_v0"]["topics"][topic]["by_k"]["3"]
            cells = []
            for window in ("all_targets", "excluding_last_14_days"):
                for definition in ("both_endpoints", "actors_only"):
                    targets = by_k[definition][window]
                    cells.append(f"{targets['reply_and_repost']:,} / {targets['all_three_layers']:,}")
        rows.append("| " + " | ".join([label, *cells]) + " |")
    return rows


def _design_c_feasibility(results):
    lines = ["**Design C feasibility before labelling (k = 3).**", ""]
    for topic, label in TOPICS.items():
        report = _load(results, f"proximity_feasibility_{topic}")
        if report is None or report["topic"] != topic or report["primary_k"] != 3:
            lines.append(f"- {label} is awaiting the k = 3 proximity aggregate.")
            continue
        cohort = report["evidence_eligible_common_cohort"]
        matched = cohort["same_post"]["reply+repost"]
        pooled = cohort["pairs"]["pooled"]
        pairs, scorable = pooled["pairs"], pooled["coverage"]["scorable"]
        post_count = matched["matched"]["posts"]
        post_noun = "post" if post_count == 1 else "posts"
        coverage = (f"Scorable share of directed pairs was {scorable / pairs:.2%} ({scorable:,} of {pairs:,})."
                    if pairs else "No directed pairs were available to score.")
        line = (
            f"- {label} matched {post_count:,} {post_noun} across replies and reposts. "
            f"In each layer, both strata had ≥1 reactor on "
            f"{matched['both_strata_at_least_one']['posts']:,} of those posts and ≥2 on "
            f"{matched['both_strata_at_least_two']['posts']:,}. {coverage}"
        )
        if topic == "russia_ukraine":
            line += " Russia–Ukraine supports only pair-level and pooled decompositions."
        lines.append(line)
    return lines


RESEARCH_QUESTIONS = (
    "**RQ1.** On the same Bluesky post, do replies connect people with opposing stances more often than reposts do? "
    "Quote is the secondary contrast.",
    "**RQ2.** How much of that gap reflects differences in the follow overlap of the pairs each layer reaches, "
    "and how much remains when pairs have comparable follow overlap?",
    "**RQ3.** Do the remaining low-overlap cross-stance links concentrate on a few accounts, tested on held-out pairs?",
)


def _replication_coverage(reports):
    if reports is None:
        return f"Common-cohort counts {PENDING}."
    deciding = reports["deciding_number_v0"]
    k = deciding["primary_k"]
    topics = deciding["topics"]
    israel = topics["israel_palestine"]["by_k"][str(k)]["common_cohort_accounts"]
    russia = topics["russia_ukraine"]["by_k"][str(k)]["common_cohort_accounts"]
    israel_topic = TOPICS["israel_palestine"]
    russia_topic = TOPICS["russia_ukraine"]
    comparison = f"Compare the pre-labelling cohorts for {russia_topic} and {israel_topic}"
    if israel:
        comparison = (f"{russia_topic}'s pre-labelling cohort is {100 * russia / israel:.0f}% "
                      f"the size of {israel_topic}'s")
    return f"{comparison} (k = {k}: {russia:,} vs {israel:,} common-cohort accounts)."


def write_brief(results: Path, checkpoints: Path, *, demo: bool) -> int:
    scope = "prefix" if demo else "full"
    pass1 = _load(results, "pass1_summary")
    if demo and (pass1 is None or pass1["scope"] != scope):
        pass1 = _load(results, "pass1_summary_prefix")
    if pass1 is not None and pass1["scope"] != scope:
        pass1 = None
    reports, pending = _pass2(results, scope, pass1)
    audit = _load(results, "release_gap")
    lines = [
        "# CP1 · Monday 7 December 2026 · TA check-in" + (" · DEMO" if demo else ""), "",
        *(["**DEMO — prefix only.** The coverage audit refers to the full release.", ""] if demo else []),
        *RESEARCH_QUESTIONS, "",
        "**Design.** Compare directed pairs on one labelled cohort against a fixed-degree null. Code reserved "
        "authored evidence on an immediate Gaza ceasefire or continued military assistance to Ukraine. "
        "Share only aggregates.", "",
        "**Two estimands.** Distinct directed pairs explain the pooled gap. The same-post headline uses "
        "Kitagawa on pooled reactors after weighting each shared post equally within each layer.",
        "The follow snapshot is undated. The difference in crossing rates at comparable follow overlap is "
        "descriptive. Influence, homophily and shared environment can give the same pattern (L11, pp. 20–23).", "",
        "**Data freeze.** Failla–Rossetti v3 (Zenodo 14669616), 29 November 2026. "
        "Eight files verified against publisher MD5s (21,957,105,933 bytes).",
        f"**Reconciliation.** {_reconciliation(pass1)}", "",
        f"**Join validity.** {_join_validity(reports)}", "",
        "**Attrition.** I–P = Israel–Palestine, R–U = Russia–Ukraine. Rows count events until the last row, "
        "which counts distinct directed pairs. At k = 3, an account has at least three reserved evidence posts.",
        "", *_attrition(reports, pass1), "",
        "**Same-post feasibility before labelling.** Cells count distinct targets with reply + repost / all three layers. "
        "Both means the reactor and target author meet k = 3. Actors only applies k to the reactor. "
        "Early excludes the last 14 publication days.",
        "", *_deciding(reports), "",
        *([*_design_c_feasibility(results), ""] if not demo else []),
        f"**Full-release coverage.** {_coverage(audit)}", "",
        "**Three-edge example.** A₁ reposts B₁ four times and A₂ once. B₁ reposts B₂ once. "
        "Crossing is 1/3 directed pairs or 4/6 events.",
        "**Ambiguous coding example.** Sympathy for Ukrainian civilians without a position on continued "
        "military assistance is insufficient stance evidence.", "",
        "**G1 passed. G2 pending.** Each topic needs independent development-set agreement, grouped out-of-fold "
        "precision, predicted common-cohort "
        "minority counts and a blinded interval-width projection. The matched-post count on the labelled "
        "cohort sets the scope of the same-post comparison.", "",
        f"**Blinded coverage.** {_replication_coverage(reports)}",
        "If both topics pass G2, Israel–Palestine is primary and Russia–Ukraine is a replication. "
        "If one passes, run design C on that topic. If neither passes, follow-only becomes primary "
        "and uses same-post overlap contrasts and held-out low-overlap bridges.", "",
        "**Feedback and logistics**", "",
        "- Feedback on the two estimands, follow-overlap measurement, and how we present the limitations.",
        "- Archive licence clarification, privacy safeguards and checkpoint logistics.",
    ]
    if pending:
        lines.insert(2, "**Pass 2 aggregates pending.** The tables below mark unavailable stages.\n")
        print(pending)
    destination = checkpoints / ("cp1_brief_demo.md" if demo else "cp1_brief.md")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(destination)
    return 3 if pending or audit is None or audit["scope"] != "full" else 0
