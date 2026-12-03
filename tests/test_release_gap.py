import duckdb

from wtad.release_gap import add_comparisons, diff_sql, summarize_time, timeline_sql


def test_multiset_keeps_duplicates_and_matches_missing_fields():
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE csv_rows (
                user_id BIGINT, replied_author BIGINT, thread_root_author BIGINT,
                reposted_author BIGINT, quoted_author BIGINT, date BIGINT
            );
            INSERT INTO csv_rows VALUES (1, 2, NULL, NULL, NULL, 202310070001),
                                        (1, 2, NULL, NULL, NULL, 202310070001),
                                        (3, NULL, NULL, 4, 5, 202310060001);
            CREATE TABLE jsonl AS SELECT DISTINCT * FROM csv_rows WHERE user_id = 1;
            CREATE TABLE timelines AS SELECT 1 AS user_id, 1 AS valid_rows,
                202310070001 AS first_date, 202310070001 AS last_date, true AS invalid_overlap;
            CREATE TABLE invalid_users AS SELECT 3 AS user_id;
        """)
        db.execute("CREATE TABLE differences AS " + diff_sql("TABLE csv_rows", "TABLE jsonl"))
        assert db.execute("""
            SELECT user_id, csv_count, jsonl_count, csv_only, jsonl_only
            FROM differences ORDER BY user_id
        """).fetchall() == [(1, 2, 1, 1, 0), (3, 1, 0, 1, 0)]
        accounts = db.execute(timeline_sql() + " ORDER BY user_id").fetchall()
        assert accounts == [(1, 1, 1, None, None, 1, None, True),
                            (3, 1, 0, None, None, None, 1, True)]


def test_calendar_puts_boundary_on_october_7():
    monthly, weekly, combinations = summarize_time([
        (20231006, True, True, False, False, 8, 2),
        (20231007, False, False, True, True, 4, 1),
    ])
    assert monthly["2023-10"]["csv_rows"] == 12
    assert monthly["2023-10"]["csv_only_share"] == .25
    assert weekly["2023-09-30"]["csv_only_rows"] == 2
    assert weekly["2023-10-07"]["csv_only_rows"] == 1
    assert combinations["quote+repost"]["csv_only_rows"] == 1


def test_layer_counts_give_reposts_precedence_over_inherited_fields():
    monthly, _, combinations = summarize_time([
        (20230930, True, True, True, True, 10, 1),
        (20231007, True, True, True, False, 20, 4),
        (20231007, False, True, False, False, 20, 0),
    ])
    result = add_comparisons({
        "monthly_by_csv_date": monthly,
        "csv_reference_field_combinations": combinations,
    })
    assert result["monthly_uniformity_diagnostic"]["degrees_of_freedom"] == 1
    assert result["monthly_uniformity_diagnostic"]["pearson_statistic"] == 0
    assert result["candidate_action_rows_by_layer"] == {
        "reply": {"csv_rows": 20, "csv_only_rows": 4, "csv_only_share": .2},
        "quote": {"csv_rows": 20, "csv_only_rows": 4, "csv_only_share": .2},
        "repost": {"csv_rows": 10, "csv_only_rows": 1, "csv_only_share": .1},
    }
