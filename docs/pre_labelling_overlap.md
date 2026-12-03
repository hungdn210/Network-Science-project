# Same-post feasibility before stance labelling

Counts from the full Pass 2 Parquet interfaces. For each threshold, start with actions whose sender and target author both have at least k reserved evidence posts. Build the intersection of accounts participating in reply, quote and repost, in either endpoint role. Induce each layer on that fixed cohort. Count distinct target posts with both a reply and a repost. The all-three count also requires a quote. Rebuild the cohort after removing targets dated in the last fourteen publication days.

| Topic | Minimum evidence posts | Common accounts | Reply + repost targets | All-three targets | Early common accounts | Early reply + repost targets | Early all-three targets |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Israel–Palestine | 1 | 5,039 | 10,878 | 3,481 | 4,860 | 10,002 | 3,226 |
| Israel–Palestine | 3 | 3,177 | 9,273 | 2,842 | 3,090 | 8,523 | 2,631 |
| Israel–Palestine | 5 | 2,324 | 8,091 | 2,410 | 2,268 | 7,450 | 2,234 |
| Russia–Ukraine | 1 | 1,412 | 3,870 | 861 | 1,333 | 3,561 | 797 |
| Russia–Ukraine | 3 | 826 | 2,893 | 561 | 785 | 2,667 | 520 |
| Russia–Ukraine | 5 | 559 | 2,404 | 429 | 535 | 2,221 | 394 |

The original Pass 2 deciding numbers apply the evidence threshold to both endpoints before common-cohort induction. This recount adds the induction. The figures above describe availability before stance coding. The G2 threshold for making same-post analysis central applies to the count on the labelled cohort.

## Recount

In DuckDB, create views `u` and `e` over the corresponding full Pass 2 `users_<topic>.parquet` and `interactions_<topic>.parquet` files. Bind k to the query parameter.

```sql
WITH eligible AS (
    SELECT "user" AS id FROM u WHERE evidence_posts >= ?
), tagged AS (
    SELECT e.* FROM e JOIN eligible a ON actor = a.id JOIN eligible b ON target_author = b.id
), windows AS (
    SELECT 'all' AS scope, * FROM tagged
    UNION ALL SELECT 'early' AS scope, * FROM tagged WHERE NOT late_target
), roles AS (
    SELECT scope, layer, actor AS id FROM windows
    UNION ALL SELECT scope, layer, target_author AS id FROM windows
), common AS (
    SELECT scope, id FROM roles GROUP BY scope, id HAVING COUNT(DISTINCT layer) = 3
), targets AS (
    SELECT w.scope, w.target_post_id, BOOL_OR(layer = 'reply') AS reply,
           BOOL_OR(layer = 'repost') AS repost, BOOL_OR(layer = 'quote') AS quote
    FROM windows w
    JOIN common a ON (a.scope, a.id) = (w.scope, w.actor)
    JOIN common b ON (b.scope, b.id) = (w.scope, w.target_author)
    GROUP BY w.scope, w.target_post_id
)
SELECT scope, (SELECT COUNT(*) FROM common c WHERE c.scope = t.scope) AS accounts,
       COUNT(*) FILTER (reply AND repost) AS reply_repost,
       COUNT(*) FILTER (reply AND repost AND quote) AS all_three
FROM targets t GROUP BY scope ORDER BY scope
```
