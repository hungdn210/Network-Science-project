"""Disk-backed joins and blinded study populations for pass 2."""

from .pass2_text import TOPICS, mask

LAYERS = ("reply", "quote", "repost")
JOIN_STATES = ("resolved", "author_mismatch", "repost_only", "id_absent", "collision", "missing_id")
EARLY_STAGES = ("raw_candidates", "valid_targets", "self_edges_removed", "duplicates_removed",
                "usable_date_and_language")
COUNTS = "count(*), count(DISTINCT actor), count(DISTINCT target_author)"


def raw_views(db, files, settings, window):
    for table, paths in files.items():
        names = ", ".join("'" + path.replace("'", "''") + "'" for path in paths)
        db.execute(f"CREATE VIEW raw_{table} AS SELECT * FROM read_parquet([{names}])")
    db.execute("""CREATE MACRO study_hash(id, seed) AS md5_number_lower(concat(seed, ':', id));
                  CREATE MACRO clean_id(id) AS CASE WHEN id >= 0 THEN id END;""")
    if "other_text" in files:
        db.execute("""CREATE VIEW released_text AS
                      SELECT member_ordinal, row_in_member, text FROM raw_authored_text
                      UNION ALL SELECT member_ordinal, row_in_member, text FROM raw_other_text;""")
    start = int(window.window_start.strftime("%Y%m%d")) * 10000
    end = int(window.window_end.strftime("%Y%m%d")) * 10000 + 2359
    db.execute(f"""CREATE MACRO usable_clock(clock) AS coalesce(clock BETWEEN {start} AND {end}
                  AND try_strptime(cast(clock AS VARCHAR), '%Y%m%d%H%M') IS NOT NULL, false)""")
    db.create_function("topic_flags", settings.dictionaries.batch, ["VARCHAR"], "UTINYINT", type="arrow")


def post_index(db):
    db.execute("""
        CREATE TABLE repeat_counts AS
        SELECT post_id, count(*) AS rows FROM raw_posts WHERE post_id >= 0
        GROUP BY post_id HAVING count(*) > 1;

        CREATE TABLE repeated_posts AS
        WITH contents AS (
            SELECT f.post_id, count(DISTINCT f.row_sha256) AS contents, count(*) AS fingerprints
            FROM raw_row_fingerprints f JOIN repeat_counts r USING (post_id) GROUP BY f.post_id
        ), first_rows AS (
            SELECT p.post_id, min(struct_pack(member := member_ordinal, ordinal := row_in_member)) AS first_row
            FROM raw_posts p JOIN repeat_counts r USING (post_id) GROUP BY p.post_id
        )
        SELECT r.*, CASE WHEN c.fingerprints = r.rows THEN c.contents
                         ELSE error('Repeated post fingerprint counts disagree') END AS contents, first_row
        FROM repeat_counts r LEFT JOIN contents c USING (post_id) JOIN first_rows f USING (post_id);
        DROP TABLE repeat_counts;

        CREATE TABLE post_index AS
        SELECT p.post_id, p.user_id, p.date, p.lang_eng, p.in_window, p.is_repost,
               p.member_ordinal, p.row_in_member, p.text_sha1,
               coalesce(r.contents > 1, false) AS collision
        FROM raw_posts p LEFT JOIN repeated_posts r USING (post_id)
        WHERE p.post_id >= 0 AND (r.post_id IS NULL OR
            struct_pack(member := p.member_ordinal, ordinal := p.row_in_member) = r.first_row);

        CREATE VIEW authored AS
        SELECT a.* FROM raw_authored_text a LEFT JOIN repeated_posts r USING (post_id)
        WHERE a.post_id >= 0 AND (r.post_id IS NULL OR (r.contents = 1 AND
            struct_pack(member := a.member_ordinal, ordinal := a.row_in_member) = r.first_row));
    """)
    row = db.execute("""
        SELECT count(*), coalesce(sum(rows - contents), 0),
               coalesce(sum(rows - 1) FILTER (contents = 1), 0),
               count(*) FILTER (contents > 1), coalesce(sum(rows) FILTER (contents > 1), 0)
        FROM repeated_posts
    """).fetchone()
    counts = dict(zip(("repeated_ids", "exact_repeat_rows_including_collisions", "exact_duplicate_rows_removed",
                       "collision_ids", "collision_rows_removed"), row, strict=True))
    counts["invalid_post_id_rows"] = db.execute(
        "SELECT count(*) FROM raw_posts WHERE clean_id(post_id) IS NULL").fetchone()[0]
    return counts


def joined_actions(db):
    db.execute("""
        CREATE TABLE action_states AS
        WITH joined AS (
            SELECT a.*, t.date AS target_date, t.lang_eng AS target_english,
                   coalesce(r.contents > 1, false) AS source_collision,
                   coalesce(r.contents = 1 AND struct_pack(member := a.member_ordinal, ordinal := a.row_in_member)
                            <> r.first_row, false) AS source_duplicate,
                   CASE WHEN a.target_post_id IS NULL THEN 'missing_id'
                        WHEN t.post_id IS NULL THEN 'id_absent'
                        WHEN t.collision THEN 'collision'
                        WHEN t.is_repost THEN 'repost_only'
                        WHEN a.target_author IS NULL OR t.user_id IS DISTINCT FROM a.target_author THEN 'author_mismatch'
                        ELSE 'resolved' END AS join_status
            FROM raw_actions a LEFT JOIN post_index t ON a.target_post_id = t.post_id
            LEFT JOIN repeated_posts r ON a.source_post_id = r.post_id
        )
        SELECT *, usable_clock(time) AS action_in_window,
               CASE WHEN join_status <> 'resolved' THEN 1
                    WHEN list_contains(flags, 'self_edge') THEN 2
                    WHEN source_collision OR source_duplicate OR clean_id(source_post_id) IS NULL THEN 3
                    WHEN actor IS NULL OR NOT usable_clock(time)
                         OR NOT usable_clock(target_date) OR NOT target_english THEN 4
                    ELSE 5 END::UTINYINT AS stage
        FROM joined;
    """)


def join_summary(db):
    summary = {layer: {scope: dict.fromkeys(JOIN_STATES, 0) for scope in ("overall", "within_window")}
               for layer in LAYERS}
    for layer, status, overall, window in db.execute("""
        SELECT layer, join_status, count(*), count(*) FILTER (action_in_window)
        FROM action_states GROUP BY layer, join_status
    """).fetchall():
        summary[layer]["overall"][status] = overall
        summary[layer]["within_window"][status] = window
    for layer in LAYERS:
        for counts in summary[layer].values():
            counts["total"] = sum(counts.values())
            counts["resolved_rate"] = counts["resolved"] / counts["total"] if counts["total"] else None
    return summary


def cleanup_summary(db):
    by_layer = {layer: {"self_edges_flagged": 0, "self_edges_removed_after_join": 0,
                        "exact_duplicates_removed_after_self_edges": 0,
                        "collision_actions_removed_after_self_edges": 0,
                        "invalid_source_ids_removed_after_self_edges": 0, "raw_action_flags": {}}
                for layer in LAYERS}
    for layer, *counts in db.execute("""
        SELECT layer, count(*) FILTER (list_contains(flags, 'self_edge')), count(*) FILTER (stage = 2),
               count(*) FILTER (stage = 3 AND source_duplicate), count(*) FILTER (stage = 3 AND source_collision),
               count(*) FILTER (stage = 3 AND clean_id(source_post_id) IS NULL)
        FROM action_states GROUP BY layer
    """).fetchall():
        by_layer[layer].update(zip(tuple(by_layer[layer])[:-1], counts, strict=True))
    for layer, flag, count in db.execute("""
        SELECT layer, flag, count(*) FROM (SELECT layer, unnest(flags) AS flag FROM action_states) f
        GROUP BY layer, flag
    """).fetchall():
        by_layer[layer]["raw_action_flags"][flag] = count
    return by_layer


def text_populations(db, settings, late_start):
    db.execute("""
        CREATE TABLE english AS
        SELECT post_id, user_id, date, topic_flags(text) AS hits FROM authored
        WHERE lang_eng AND in_window AND usable_clock(date) AND user_id >= 0;
    """)
    values = ", ".join(f"('{topic}', {mask(topic, settings.anchor_dictionary)})" for topic in TOPICS)
    db.execute(f"""
        CREATE TABLE topical_posts AS
        SELECT labels.topic, e.post_id, e.user_id
        FROM english e CROSS JOIN (VALUES {values}) labels(topic, bit) WHERE e.hits & labels.bit <> 0;

        CREATE TABLE evidence AS
        SELECT * FROM topical_posts WHERE study_hash(post_id, {settings.label_seed}) % 100 < {settings.evidence_percent};

        CREATE TABLE evidence_ids AS SELECT DISTINCT post_id FROM evidence;
        CREATE TABLE evidence_hashes AS
        SELECT DISTINCT p.text_sha1 AS hash FROM post_index p JOIN evidence_ids e USING (post_id);

        CREATE TABLE excluded_posts AS
        SELECT p.post_id, e.post_id IS NOT NULL AS reserved
        FROM post_index p JOIN evidence_hashes h ON p.text_sha1 = h.hash
        LEFT JOIN evidence_ids e ON p.post_id = e.post_id
        WHERE NOT p.is_repost AND NOT p.collision;

        CREATE TABLE topic_events AS
        SELECT p.topic, a.*, source_e.post_id IS NOT NULL AND a.layer <> 'repost' AS source_excluded,
               target_e.post_id IS NOT NULL AS target_excluded, a.target_date >= {late_start} AS late_target
        FROM action_states a JOIN topical_posts p ON a.target_post_id = p.post_id
        LEFT JOIN excluded_posts source_e ON a.source_post_id = source_e.post_id
        LEFT JOIN excluded_posts target_e ON a.target_post_id = target_e.post_id
        WHERE a.stage = 5;

        CREATE VIEW retained AS SELECT * FROM topic_events WHERE NOT source_excluded AND NOT target_excluded;
        CREATE TABLE evidence_counts AS
        SELECT topic, user_id, count(*) AS evidence_posts, list(post_id ORDER BY post_id) AS evidence_post_ids
        FROM evidence GROUP BY topic, user_id;
        CREATE TABLE event_evidence AS
        SELECT r.*, coalesce(s.evidence_posts, 0) AS actor_evidence, coalesce(t.evidence_posts, 0) AS target_evidence
        FROM retained r LEFT JOIN evidence_counts s ON (r.topic, r.actor) = (s.topic, s.user_id)
        LEFT JOIN evidence_counts t ON (r.topic, r.target_author) = (t.topic, t.user_id);
        CREATE TABLE endpoint_cohort AS
        WITH thresholds AS (SELECT unnest({list(settings.thresholds)}) AS k), participation AS (
            SELECT topic, layer, k, unnest([actor, target_author]) AS user_id
            FROM event_evidence CROSS JOIN thresholds WHERE least(actor_evidence, target_evidence) >= k
        )
        SELECT topic, k, user_id FROM participation GROUP BY topic, k, user_id
        HAVING count(DISTINCT layer) = {len(LAYERS)};
        CREATE VIEW common_events AS
        SELECT r.*, s.k FROM event_evidence r
        JOIN endpoint_cohort s ON (r.topic, r.actor) = (s.topic, s.user_id)
        JOIN endpoint_cohort t ON (r.topic, r.target_author, s.k) = (t.topic, t.user_id, t.k)
        WHERE least(r.actor_evidence, r.target_evidence) >= s.k;
    """)


def dictionary_summary(db):
    tiers = ("strict", "broad", "superset")
    conditions = [f"hits & {mask(topic, tier)} <> 0" for topic in TOPICS for tier in tiers]
    overlap = [f"({conditions[i]}) AND ({conditions[i + len(tiers)]})" for i in range(len(tiers))]
    queries = ", ".join(f"count(*) FILTER ({condition})" for condition in conditions + overlap)
    total, *counts = db.execute(f"SELECT count(*), {queries} FROM english").fetchone()
    return {"english_authored_posts": total,
            "hits": {topic: dict(zip(tiers, counts[i * len(tiers):(i + 1) * len(tiers)], strict=True))
                     for i, topic in enumerate(TOPICS)},
            "overlap": dict(zip(tiers, counts[-len(tiers):], strict=True))}


def layer_counts(db, table, condition, params=()):
    counts = {layer: dict(events=0, distinct_sources=0, distinct_targets=0) for layer in LAYERS}
    for layer, events, sources, targets in db.execute(
        f"SELECT layer, {COUNTS} FROM {table} WHERE {condition} GROUP BY layer", params
    ).fetchall():
        counts[layer] = dict(events=events, distinct_sources=sources, distinct_targets=targets)
    return counts


def evaluate(db, settings):
    early = {name: layer_counts(db, "action_states", "stage >= ?", [stage])
             for stage, name in enumerate(EARLY_STAGES, 1)}
    attrition = {}
    deciding = {}
    for topic in TOPICS:
        topical = layer_counts(db, "topic_events", "topic = ?", [topic])
        after_evidence = layer_counts(db, "retained", "topic = ?", [topic])
        thresholds = {}
        for k in settings.thresholds:
            proxy = layer_counts(db, "event_evidence", "topic = ? AND least(actor_evidence, target_evidence) >= ?",
                                 [topic, k])
            cohort = layer_counts(db, "common_events", "topic = ? AND k = ?", [topic, k])
            pairs = layer_counts(db, "(SELECT DISTINCT layer, actor, target_author FROM common_events "
                                 "WHERE topic = ? AND k = ?)", "true", [topic, k])
            thresholds[str(k)] = {"both_endpoints_with_evidence": proxy, "common_cohort_events": cohort,
                                  "unique_ordered_pairs": pairs}
        attrition[topic] = {"stages_1_to_6": early | {"topic_match": topical},
                            "after_evidence_exclusion": after_evidence, "stages_7_to_9_by_k": thresholds}
        users = db.execute("SELECT count(*) FROM evidence_counts WHERE topic = ?", [topic]).fetchone()[0]
        deciding[topic] = {"accounts_with_any_evidence": users,
                          "by_k": {str(k): deciding_counts(db, topic, k) for k in settings.thresholds}}
    evidence = db.execute("SELECT count(*) FILTER (reserved), count(*) FILTER (NOT reserved), count(*) "
                          "FROM excluded_posts").fetchone()
    splits = dict(zip(("reserved_post_ids", "additional_exact_text_copy_ids", "excluded_authored_post_ids"),
                      evidence, strict=True))
    for topic in TOPICS:
        counts = db.execute("""
            SELECT layer, count(*) FILTER (source_excluded), count(*) FILTER (target_excluded),
                   count(*) FILTER (source_excluded AND target_excluded),
                   count(*) FILTER (source_excluded OR target_excluded), count(*) FILTER (late_target)
            FROM topic_events WHERE topic = ? GROUP BY layer
        """, [topic]).fetchall()
        attrition[topic]["evidence_exclusions"] = {
            layer: dict(zip(("source", "target", "both", "either", "late_targets_before_exclusion"),
                            next((row[1:] for row in counts if row[0] == layer), (0,) * 5), strict=True))
            for layer in LAYERS
        }
    return attrition, deciding, splits


def deciding_counts(db, topic, k):
    accounts = db.execute("SELECT count(*) FROM evidence_counts WHERE topic = ? AND evidence_posts >= ?",
                          [topic, k]).fetchone()[0]
    presence = db.execute("""
        WITH by_post AS (
            SELECT target_post_id, late_target, bool_or(layer = 'reply') AS reply,
                   bool_or(layer = 'repost') AS repost, bool_or(layer = 'quote') AS quote, target_evidence
            FROM event_evidence WHERE topic = ? AND actor_evidence >= ?
            GROUP BY target_post_id, late_target, target_evidence
        )
        SELECT eligible, count(*) FILTER (reply AND repost), count(*) FILTER (reply AND repost AND quote),
               count(*) FILTER (reply AND repost AND NOT late_target),
               count(*) FILTER (reply AND repost AND quote AND NOT late_target)
        FROM by_post CROSS JOIN (VALUES (true), (false)) definitions(eligible)
        WHERE NOT eligible OR target_evidence >= ? GROUP BY eligible
    """, [topic, k, k]).fetchall()
    cohort = db.execute("SELECT count(*) FROM endpoint_cohort WHERE topic = ? AND k = ?", [topic, k]).fetchone()[0]
    by_definition = {eligible: counts for eligible, *counts in presence}

    def scope_counts(eligible):
        all_two, all_three, early_two, early_three = by_definition.get(eligible, (0, 0, 0, 0))
        return {"all_targets": {"reply_and_repost": all_two, "all_three_layers": all_three},
                "excluding_last_14_days": {"reply_and_repost": early_two, "all_three_layers": early_three}}

    return {"proxy_labellable_accounts": accounts, "common_cohort_accounts": cohort,
            "both_endpoints": scope_counts(True), "actors_only": scope_counts(False)}


def export_interfaces(db, directory, topic):
    interactions = directory / f"interactions_{topic}.parquet"
    users = directory / f"users_{topic}.parquet"
    db.execute("""COPY (SELECT actor, target_author, layer, target_post_id, time, time_kind, flags,
                              source_post_id, late_target FROM retained WHERE topic = ?)
                  TO ? (FORMAT PARQUET, COMPRESSION ZSTD)""", [topic, str(interactions)])
    db.execute("""
        COPY (
            WITH participation AS (
                SELECT actor AS user_id, layer, true AS outgoing FROM retained WHERE topic = ?
                UNION ALL
                SELECT target_author AS user_id, layer, false AS outgoing FROM retained WHERE topic = ?
            ), activity AS (
                SELECT user_id, count(*) FILTER (outgoing) AS outgoing_events, count(*) FILTER (NOT outgoing) AS incoming_events,
                       count(*) FILTER (outgoing AND layer = 'reply') AS replies_sent,
                       count(*) FILTER (outgoing AND layer = 'quote') AS quotes_sent,
                       count(*) FILTER (outgoing AND layer = 'repost') AS reposts_sent,
                       count(*) FILTER (NOT outgoing AND layer = 'reply') AS replies_received,
                       count(*) FILTER (NOT outgoing AND layer = 'quote') AS quotes_received,
                       count(*) FILTER (NOT outgoing AND layer = 'repost') AS reposts_received
                FROM participation GROUP BY user_id
            ), included AS (
                SELECT user_id FROM activity UNION SELECT user_id FROM evidence_counts WHERE topic = ?
            ), authored_activity AS (
                SELECT e.user_id, count(*) AS authored_english_posts
                FROM english e JOIN included i USING (user_id) GROUP BY e.user_id
            ), topical_activity AS (
                SELECT user_id, count(*) AS authored_topical_posts FROM topical_posts WHERE topic = ? GROUP BY user_id
            )
            SELECT i.user_id AS "user", coalesce(b.authored_english_posts, 0) AS authored_english_posts,
                   coalesce(p.authored_topical_posts, 0) AS authored_topical_posts,
                   coalesce(a.outgoing_events, 0) AS outgoing_events, coalesce(a.incoming_events, 0) AS incoming_events,
                   coalesce(a.replies_sent, 0) AS replies_sent, coalesce(a.quotes_sent, 0) AS quotes_sent,
                   coalesce(a.reposts_sent, 0) AS reposts_sent, coalesce(a.replies_received, 0) AS replies_received,
                   coalesce(a.quotes_received, 0) AS quotes_received, coalesce(a.reposts_received, 0) AS reposts_received,
                   coalesce(e.evidence_posts, 0) AS evidence_posts,
                   coalesce(e.evidence_post_ids, []::BIGINT[]) AS evidence_post_ids
            FROM included i LEFT JOIN activity a USING (user_id)
            LEFT JOIN authored_activity b USING (user_id) LEFT JOIN topical_activity p USING (user_id)
            LEFT JOIN evidence_counts e ON e.topic = ? AND i.user_id = e.user_id
        ) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)
    """, [topic, topic, topic, topic, topic, str(users)])
    return interactions, users
