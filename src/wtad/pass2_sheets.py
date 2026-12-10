"""Private topicality samples, hand traces, and repost hash diagnostics."""

from collections import Counter
import csv
from hashlib import sha256
import hmac
import json
from random import Random
import secrets

from .coding_roster import has_labels, sheet_name
from .pass2_tables import EARLY_STAGES, LAYERS
from .pass2_text import TOPICS, mask, mismatch_kind

STRATA = ("strict", "broad_only", "superset_only", "other")
HASH_CLASSES = ("match", "original_hash_unavailable", "carried_hash_unavailable", "both_hashes_unavailable",
                "whitespace_only", "mention_replacement_compatible", "mention_and_whitespace_compatible",
                "other_text_difference")


def write_csv(path, fields, rows, *, encoding="utf-8-sig"):
    with path.open("w", encoding=encoding, newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def check_topicality_templates(sheets):
    for path in (*sheets.glob("topicality_*.csv"), *sheets.glob("*__topicality__*__fill_column_topical_yes_no.csv")):
        if has_labels(path, ("topical_yes_no",)):
            raise ValueError(f"Archive the existing topicality return and its matching key before regenerating {path}")


def query_rows(db, sql, parameters=()):
    result = db.execute(sql, parameters)
    names = [column[0] for column in result.description]
    return [dict(zip(names, row, strict=True)) for row in result.fetchall()]


def inclusion_probability(population, enriched, total_population, total_enriched, random_n):
    first = enriched / population if population else 0
    remainder = total_population - total_enriched
    second = random_n / remainder if remainder else 0
    return first + (1 - first) * second


def spreadsheet_text(text):
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def coding_sample(db, topic, settings):
    db.execute(f"""CREATE OR REPLACE TEMP VIEW coding_frame AS SELECT post_id,
        CASE WHEN hits & {mask(topic, 'strict')} <> 0 THEN 'strict'
             WHEN hits & {mask(topic, 'broad')} <> 0 THEN 'broad_only'
             WHEN hits & {mask(topic, 'superset')} <> 0 THEN 'superset_only' ELSE 'other' END AS stratum
        FROM english""")
    populations = dict.fromkeys(STRATA, 0) | dict(db.execute(
        "SELECT stratum, count(*) FROM coding_frame GROUP BY stratum").fetchall())
    selected = []
    limit = settings.coding_per_stratum
    for stratum in STRATA[:-1]:
        selected.extend(db.execute("""
            SELECT post_id, stratum, 'enrichment' FROM coding_frame WHERE stratum = ?
            ORDER BY study_hash(post_id, ?), post_id LIMIT ?
        """, [stratum, settings.coding_enrichment_seed, limit]).fetchall())
    enriched_ids = [row[0] for row in selected]
    selected.extend(db.execute("""
        SELECT f.post_id, f.stratum, 'random' FROM coding_frame f
        ANTI JOIN (SELECT unnest(?::BIGINT[]) AS post_id) s USING (post_id)
        ORDER BY study_hash(f.post_id, ?), f.post_id LIMIT ?
    """, [enriched_ids, settings.coding_random_seed, limit]).fetchall())
    lookup = db.execute("""
        SELECT post_id, text FROM authored JOIN (SELECT unnest(?::BIGINT[]) AS post_id) s USING (post_id)
        ORDER BY study_hash(post_id, ?), post_id
    """, [[row[0] for row in selected], settings.trace_seed]).fetchall()
    drawn = Counter(stratum for _, stratum, draw in selected if draw == "enrichment")
    by_id = {post_id: (stratum, draw) for post_id, stratum, draw in selected}
    total = sum(populations.values())
    random_n = len(selected) - len(enriched_ids)
    rows = []
    for post_id, text in lookup:
        stratum, draw = by_id[post_id]
        probability = inclusion_probability(populations[stratum], drawn[stratum], total, len(enriched_ids), random_n)
        rows.append(dict(post_id=post_id, text=text, stratum=stratum, draw=draw, inclusion_probability=probability))
    return rows, {"population_by_stratum": populations, "enriched_draws": dict.fromkeys(STRATA[:-1], 0) | dict(drawn),
                  "random_draws": random_n, "total_draws": len(rows), "requested_per_draw": limit}


def export_coding(db, sheets, keys, settings, secret, names):
    summary = {}
    (role, person), = names.items()
    for topic in TOPICS:
        rows, summary[topic] = coding_sample(db, topic, settings)
        Random(f"{settings.trace_seed}:{topic}:topicality:{role}").shuffle(rows)
        coding = []
        key = []
        for row in rows:
            # Use topic-specific pseudonyms so the two sheets can be coded independently.
            display = "p_" + hmac.new(secret, f"{topic}:{row['post_id']}".encode(), sha256).hexdigest()
            coding.append(dict(display_id=display, text=spreadsheet_text(row["text"]), topical_yes_no=""))
            key.append({"display_id": display} | {name: row[name] for name in
                        ("post_id", "stratum", "draw", "inclusion_probability")})
        write_csv(sheets / sheet_name(person, "topicality", topic), ("display_id", "text", "topical_yes_no"), coding)
        write_csv(keys / f"topicality_{topic}_key.csv",
                  ("display_id", "post_id", "stratum", "draw", "inclusion_probability"), key)
    return summary


def trace_sample(db, settings):
    traces = {}
    for topic in TOPICS:
        by_layer = {}
        for layer in LAYERS:
            by_layer[layer] = query_rows(db, """
                SELECT *, 'random_retained' AS sample FROM retained WHERE topic = ? AND layer = ?
                ORDER BY study_hash(source_post_id, ?), source_post_id LIMIT ?
            """, [topic, layer, settings.trace_seed, settings.traces_per_layer])
        for flag, condition in (("inherited_reply", "layer = 'repost'"), ("dual_action", "layer IN ('reply', 'quote')")):
            retained = query_rows(db, f"""
                SELECT *, ? AS sample FROM retained WHERE topic = ? AND {condition} AND list_contains(flags, ?)
                ORDER BY study_hash(source_post_id, ?), source_post_id, layer LIMIT 1
            """, [f"{flag}_retained", topic, flag, settings.trace_seed])
            if not retained:
                retained = query_rows(db, f"""
                    SELECT a.*, ? AS topic, coalesce(e.source_excluded, false) AS source_excluded,
                           coalesce(e.target_excluded, false) AS target_excluded,
                           coalesce(e.late_target, false) AS late_target, ? AS sample
                    FROM action_states a LEFT JOIN topic_events e
                      ON (e.member_ordinal, e.row_in_member, e.layer, e.topic) =
                         (a.member_ordinal, a.row_in_member, a.layer, ?)
                    WHERE a.{condition} AND list_contains(a.flags, ?)
                    ORDER BY e.topic IS NOT NULL DESC, a.stage DESC, study_hash(a.source_post_id, ?),
                             a.source_post_id, a.member_ordinal, a.row_in_member, a.layer LIMIT 1
                """, [topic, f"{flag}_diagnostic", topic, flag, settings.trace_seed])
            if retained:
                chosen = retained[0]
                # A dual actor emits a reply and a quote. Include both from that row for inspection.
                if flag == "dual_action":
                    companion = query_rows(db, """
                        SELECT a.*, ? AS topic, coalesce(e.source_excluded, false) AS source_excluded,
                               coalesce(e.target_excluded, false) AS target_excluded,
                               coalesce(e.late_target, false) AS late_target, ? AS sample
                        FROM action_states a LEFT JOIN topic_events e
                          ON (e.member_ordinal, e.row_in_member, e.layer, e.topic) =
                             (a.member_ordinal, a.row_in_member, a.layer, ?)
                        WHERE a.member_ordinal = ? AND a.row_in_member = ? AND a.layer <> ?
                    """, [topic, "dual_action_companion", topic, chosen["member_ordinal"],
                          chosen["row_in_member"], chosen["layer"]])
                    for link in companion:
                        by_layer[link["layer"]].append(link)
                by_layer[chosen["layer"]].append(chosen)
        traces[topic] = by_layer
    return traces


def repost_diagnostics(db, settings):
    db.execute("""
        CREATE TABLE repost_hashes AS
        SELECT a.source_post_id, a.member_ordinal, a.row_in_member, a.target_post_id,
               t.member_ordinal AS target_member, t.row_in_member AS target_row, a.action_in_window,
               CASE WHEN s.post_id IS NULL THEN error('Missing source post for a clean repost')
                    WHEN t.text_sha1 IS NULL AND s.text_sha1 IS NULL THEN 'both_hashes_unavailable'
                    WHEN t.text_sha1 IS NULL THEN 'original_hash_unavailable'
                    WHEN s.text_sha1 IS NULL THEN 'carried_hash_unavailable'
                    WHEN s.text_sha1 = t.text_sha1 THEN 'match'
                    ELSE 'needs_classification' END AS kind
        FROM action_states a
        JOIN post_index t ON a.target_post_id = t.post_id
        LEFT JOIN post_index s ON (a.source_post_id, a.member_ordinal, a.row_in_member) =
                                  (s.post_id, s.member_ordinal, s.row_in_member)
        WHERE a.layer = 'repost' AND a.join_status = 'resolved'
          AND NOT a.source_collision AND NOT a.source_duplicate AND clean_id(a.source_post_id) IS NOT NULL;
    """)
    counts = {scope: dict.fromkeys(HASH_CLASSES, 0) for scope in ("overall", "within_window")}
    unmatched = 0
    for kind, total, window in db.execute("""
        SELECT kind, count(*), count(*) FILTER (action_in_window) FROM repost_hashes GROUP BY kind
    """).fetchall():
        if kind == "needs_classification":
            unmatched = total
        else:
            counts["overall"][kind] = total
            counts["within_window"][kind] = window
    examples = mismatch_examples(db, settings, counts) if unmatched else []
    if unmatched != sum(counts["overall"][kind] for kind in HASH_CLASSES[4:]):
        raise ValueError("Retained text counts disagree with unequal repost hashes")
    for by_kind in counts.values():
        comparable = by_kind["match"] + sum(by_kind[kind] for kind in HASH_CLASSES[4:])
        by_kind["resolved_clean_reposts"] = sum(by_kind.values())
        by_kind["comparable_pairs"] = comparable
        by_kind["match_rate"] = by_kind["match"] / comparable if comparable else None
    db.execute("DROP TABLE repost_hashes")
    return counts, examples


def mismatch_examples(db, settings, counts):
    reader = db.sql("""
        SELECT r.source_post_id, r.target_post_id, r.action_in_window, c.text AS carried, t.text AS original
        FROM repost_hashes r
        JOIN raw_other_text c USING (member_ordinal, row_in_member)
        JOIN released_text t ON (r.target_member, r.target_row) = (t.member_ordinal, t.row_in_member)
        WHERE r.kind = 'needs_classification'
        ORDER BY r.member_ordinal, r.row_in_member
    """).to_arrow_reader(1024)
    examples = []
    example_counts = Counter()
    with reader:
        for batch in reader:
            for row in batch.to_pylist():
                kind = mismatch_kind(row["carried"], row["original"])
                counts["overall"][kind] += 1
                counts["within_window"][kind] += int(row["action_in_window"])
                if example_counts[kind] < settings.mismatch_examples:
                    examples.append(dict(kind=kind, source_post_id=row["source_post_id"],
                                         target_post_id=row["target_post_id"], carried_text=spreadsheet_text(row["carried"]),
                                         original_text=spreadsheet_text(row["original"])))
                    example_counts[kind] += 1
    return examples


def trace_outcomes(db, topic, row, threshold):
    stages = {name: row["stage"] >= n for n, name in enumerate(EARLY_STAGES, start=1)}
    actor_post, target_post, layer = (row[k] for k in ("source_post_id", "target_post_id", "layer"))
    topical = db.execute("SELECT EXISTS (SELECT 1 FROM topical_posts WHERE topic = ? AND post_id = ?)",
                         [topic, target_post]).fetchone()[0]
    stages["topic_match"] = row["stage"] == 5 and topical
    stages["after_evidence_exclusion"] = stages["topic_match"] and not (row["source_excluded"] or row["target_excluded"])
    proxy = db.execute("""SELECT EXISTS (SELECT 1 FROM event_evidence
        WHERE topic = ? AND source_post_id = ? AND layer = ? AND least(actor_evidence, target_evidence) >= ?)""",
                       [topic, actor_post, layer, threshold]).fetchone()[0]
    cohort, representative = db.execute("""
        SELECT count(*) FILTER (source_post_id = ?) > 0,
               first(source_post_id ORDER BY time, source_post_id, target_post_id) = ?
        FROM common_events WHERE topic = ? AND layer = ? AND k = ? AND actor = ? AND target_author = ?
    """, [actor_post, actor_post, topic, layer, threshold, row["actor"], row["target_author"]]).fetchone()
    stages["both_endpoints_with_evidence"] = stages["after_evidence_exclusion"] and proxy
    stages["common_cohort_events"] = stages["both_endpoints_with_evidence"] and cohort
    stages["unique_ordered_pairs"] = stages["common_cohort_events"] and bool(representative)
    return stages


def export_traces(db, sheets, traces, settings):
    actions = [row for layers in traces.values() for rows in layers.values() for row in rows]
    ids = sorted({row["target_post_id"] for row in actions
                  if row["target_post_id"] is not None and row["join_status"] != "collision"})
    addresses = {(row["member_ordinal"], row["row_in_member"]) for row in actions}
    targets = dict(db.execute("""
        SELECT post_id, (member_ordinal, row_in_member) FROM post_index
        WHERE post_id IN (SELECT unnest(?::BIGINT[]))
    """, [ids]).fetchall())
    addresses.update(targets.values())
    members, ordinals = zip(*sorted(addresses)) if addresses else ([], [])
    lookup = {(row["member_ordinal"], row["row_in_member"]): row for row in query_rows(db, """
        WITH requested AS (SELECT unnest(?::BIGINT[]) AS member_ordinal, unnest(?::BIGINT[]) AS row_in_member)
        SELECT p.* EXCLUDE (text_sha1), t.text FROM requested r
        JOIN raw_posts p USING (member_ordinal, row_in_member)
        LEFT JOIN released_text t USING (member_ordinal, row_in_member)
    """, [list(members), list(ordinals)])}
    summary = {}
    for topic, by_layer in traces.items():
        summary[topic] = {}
        for layer, rows in by_layer.items():
            exported = []
            outcome_cache = {}
            for row in rows:
                address = (row["member_ordinal"], row["row_in_member"])
                raw = lookup[address]
                if raw.get("post_id") != row["source_post_id"]:
                    raise ValueError("Hand trace actor ID differs at its recorded archive ordinal")
                actor = {name: raw.get(name) for name in
                         ("post_id", "user_id", "date", "langs", "text", "reply_to", "replied_author", "quotes",
                          "quoted_author", "repost_from", "reposted_author", "thread_root", "thread_root_author")}
                actor |= {"member_ordinal": address[0], "row_in_member": address[1]}
                target = lookup.get(targets.get(row["target_post_id"])) if row["join_status"] != "collision" else None
                target_text = target["text"] if target else None
                if address not in outcome_cache:
                    outcome_cache[address] = trace_outcomes(db, topic, row, settings.primary_threshold)
                exported.append(dict(sample=row["sample"], actor_row=json.dumps(actor, ensure_ascii=False),
                                     target_row=json.dumps(target, ensure_ascii=False),
                                     dictionary_hits=json.dumps(settings.dictionaries.hits(
                                         target_text, topic, settings.anchor_dictionary), ensure_ascii=False),
                                     flags=json.dumps(row["flags"]), join_status=row["join_status"],
                                     attrition_at_primary_k=json.dumps(outcome_cache[address]),
                                     late_target=row["late_target"], source_evidence_copy=row["source_excluded"],
                                     target_evidence_copy=row["target_excluded"]))
            fields = ("sample", "actor_row", "target_row", "dictionary_hits", "flags", "join_status",
                      "attrition_at_primary_k", "late_target", "source_evidence_copy", "target_evidence_copy")
            write_csv(sheets / f"hand_trace_{topic}_{layer}.csv", fields, exported)
            summary[topic][layer] = dict(Counter(row["sample"] for row in rows))
    return summary


def coding_secret(existing, destination):
    secret = existing.read_bytes() if existing.is_file() else secrets.token_bytes(32)
    if len(secret) != 32:
        raise ValueError("Invalid private coding pseudonym key")
    destination.write_bytes(secret)
    return secret
