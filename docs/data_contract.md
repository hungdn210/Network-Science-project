# Failla and Rossetti v3 data contract

The source is the [Bluesky Social Dataset v3, Zenodo record 14669616](https://doi.org/10.5281/zenodo.14669616). The format was checked against `scripts/cleaning&processing/clean_data.py` and `scripts/cleaning&processing/interactions.py` inside `scripts.tar.gz`, the initial archive members and CSV lines, and a streaming audit of the first 500 user files in archive order.

## Files and fields

`user_posts.tar.gz` contains a top-level `user_posts/` directory with one `<user_id>.jsonl` per timeline. Each line is a JSON object. All 50,025 sampled rows have the same 20 fields.

| Observed type | Fields |
| --- | --- |
| Integer | `post_id`, `user_id`, `date`, `like_count`, `reply_count`, `repost_count` |
| String | `instance`, `text` |
| Integer or JSON null | `reply_to`, `replied_author`, `thread_root`, `thread_root_author`, `repost_from`, `reposted_author`, `quotes`, `quoted_author`, `sent_label` |
| List or JSON null | `langs`, `labels` |
| Float or JSON null | `sent_score` |

List items observed in the sample were strings. The cleaner maps `langs` to ISO 639-3 codes and uses `None` for unknown mappings, so consumers should also allow null list items. `labels` carries content warning values. These fields are distinct from the released sentiment annotations `sent_label` and `sent_score`, which are absent from the 18-field output in `clean_data.py` and present in the published JSONL.

`interactions.csv.gz` is headerless. Its order is `user, replied_author, thread_root_author, reposted_author, quoted_author, date`, where `user` is `user_id` in the JSONL. Integer fields print as decimal and nulls print as the literal string `None`. The author's writer uses a truthiness gate on the four target-author fields. An interaction whose only target-author value is zero therefore disappears from the CSV. A row can carry multiple target-author fields, including inherited ones. The JSONL provides the post ID references and context needed for classification and joins.

## IDs and references

The cleaner assigns IDs from one dictionary to keys formed by concatenating a URI and a handle in that order. It starts the dictionary empty and assigns `len(ids)` to a new key, so post ID zero is valid. Author fields contain integer IDs from the handle-to-user mapping. The classifier accepts zero as a user ID as well.

| Field | Key passed into the ID mapping |
| --- | --- |
| `post_id` | Row post URI + crawled timeline handle |
| `reply_to` | Immediate parent URI + parent author's handle |
| `thread_root` | Root post URI + root author's handle |
| `quotes` | Embedded quoted record URI + quoted author's handle, when the embed supplies an author |
| `repost_from` | Shared post URI + original author's handle, when that handle differs from the crawled handle |

A repost's `post_id` identifies the shared URI on the reposter's timeline, with a different key from the original author's own row. Repeat sightings of the same URI on the same timeline reuse `post_id`. A target key can be allocated when a reference is encountered, independent of whether a matching row appears in the release. Resolving `repost_from` requires the original post to be present in the original author's timeline data under the same URI and handle. A crawl of that author alone does not guarantee inclusion. For a target join, check the intended `post_id` and `user_id` together. The source cleaner's handle comparison prevents a same-handle self-repost from appearing as a repost row. If both sightings are emitted, they reuse the original row's `post_id`. This could explain some of the 226 identical within-file repeats in the first 500 members. The released rows do not establish their cause. The fixture includes a self-repost to exercise explicit self-edge handling.

## Clocks, text, and action precedence

The cleaner reads `post.record.createdAt` with a `created_at` fallback when the primary key is absent. It checks the calendar day against the inclusive archive window, then formats `date` as integer `YYYYMMDDHHMM`, without converting the parsed timestamp to another time zone. For an authored reply or quote this is its action time. A repost carries the shared record's creation time and text, together with any reply context and quoted embed supplied for the shared post. Reposter stance evidence uses authored text only. Check `repost_from` or `reposted_author` first, then treat reply and quote as independent actions on authored rows.

The cleaner finds mention-shaped strings, drops the `@` from the matched handle, and passes the unescaped handle to `re.sub` as a pattern over the whole text. A dot can match any non-newline character, and the substitution can change matching substrings outside mentions. It can also leave the original `@` alongside the `@` in the replacement. Keyword matching runs on this transformed text. A keyword can be altered or lost, so inspect dictionary hits and near-misses on the released text.

## First 500 user files

Counts include repeated rows. Authored reply and quote counts each include authored dual actions. Inherited reply and quote counts each include reposts of dual actions.

| Row type | Count |
| --- | ---: |
| All rows | 50,025 |
| Authored total | 34,226 |
| Authored plain | 22,430 |
| Authored reply | 10,755 |
| Authored quote | 1,059 |
| Authored dual action | 18 |
| Repost total | 15,799 |
| Repost of reply | 785 |
| Repost of quote | 2,569 |
| Repost of dual action | 25 |

`langs` is null on 666 of 50,025 rows (1.3313%). `date` ranges from `202304061229` to `202403182356`. There are 49,799 distinct `post_id` values. Within files, 226 rows repeat an earlier ID and all match the first occurrence field for field. Across files, the count of IDs appearing in more than one file is zero. All sampled `user_id` values match their file's numeric stem.

| Post reference | Non-null rows | Rows whose ID appears in sample | Distinct target IDs | Distinct target IDs seen |
| --- | ---: | ---: | ---: | ---: |
| `reply_to` | 11,540 | 1,538 | 11,344 | 1,496 |
| `quotes` | 3,628 | 211 | 3,487 | 199 |
| `repost_from` | 15,799 | 0 | 15,602 | 0 |

These are ID membership counts within a fixed file-order sample. They say nothing about full-archive join rates. They include inherited fields and do not check target authors. To reproduce the counts, set the cache as in the README and run:

```powershell
uv run python scripts/audit_format.py D:/Network_Science_Data/Failla_Rossetti_v3/user_posts.tar.gz
```

## Pass 1 Parquet

Chunk names and row order follow the tar stream. A member ordinal counts regular `user_posts/*.jsonl` files starting at 1. Row numbers start at 1 and count physical lines, including quarantined lines. The two ordinals address a released row even when several rows share a post ID.

| Private table | Row and field contract |
| --- | --- |
| `posts` | One row per accepted JSON object. IDs, date and references are nullable signed 64-bit integers. `langs` is a nullable list of nullable strings. A scalar language string is represented as a one-element list. The binary 20-byte `text_sha1` hashes each string after NFC and CRLF/CR-to-LF normalization, preserving case and other whitespace. Empty strings have the usual SHA-1 of the empty string. Null or absent text has a null hash. |
| `actions` | One row per classified action. `source_post_id` is the timeline row's own `post_id`, distinct from `target_post_id`. Both legs of an authored dual action share the source ID and archive address. The address distinguishes exact repeats and collisions. |
| `authored_text` | Original nonblank text of authored rows in all languages, with the post ID, user ID, date, language and window flags, and archive address. |
| `other_text` | Original non-null text absent from `authored_text`, keyed by archive address. This includes repost-carried text and authored empty or whitespace-only text. Pass 2 uses it for hand traces and classification of unequal hashes. |
| `authored_text_candidates`, `random_text_sample` | Authored text selected by the retention dictionary or the seeded post-ID sample, respectively. |
| `row_fingerprints` | SHA-256 of canonical JSON over every released field of each accepted row. |
| `invalid_rows` | Archive address and member name, exception class and message, line length in bytes, binary 32-byte SHA-256, and the exact line bytes including the line terminator when present. A quarantined line produces no rows in the other tables. |

Pass 1 validates UTF-8, JSON and the fields it extracts. The three core keys `post_id`, `user_id` and `date` must be present. Other fields retained only in the row fingerprint are treated as opaque JSON. Reconciliation checks the invalid-row total and breakdown against the extraction manifest. Its threshold uses all physical input lines as the denominator.

## Pass 2 inputs

Pass 2 validates the completed manifest against the verified release manifest under `derived/manifests/` and reads Parquet under the matching pass-1 directory. It uses the explicit `source_post_id` in its interaction output. Repost comparisons join the action's source and resolved original to `posts.text_sha1`; both hashes must be present for a comparable pair. Released text for private diagnostics comes from the two derived text tables.

## Conover et al. Twitter 2010 release

The S2 benchmark reads the ZIP in `D:/Network_Science_Data/conover2011/`. The downloader pins the byte lengths and MD5s of the ZIP and the separate licence file to the Zenodo API inventory for record 4589065. The bundled `data_format_specification.docx` declares CC BY-SA 3.0. Zenodo provides a separate `LICENSE.CC-BY-NC-ND-4.0.txt` notice and identifies the record licence as `other-open` in its API metadata. These notices conflict. Keep the release files outside the repository and publish only aggregates. Cite Conover et al. (2011). [Zenodo record and licence file](https://zenodo.org/records/4589065)

The benchmark reads the tab-delimited `.nodes` and `.edgelist` members directly. Node labels are `left`, `right`, or `-` for unassigned. An edge row contains source index, target index, interaction type, URL count, Unix timestamp and optional hashtags. The `retweet` rows are stored as original author → retweeter and are reversed to actor → original author. Rows marked `reply` combine mentions and replies, already oriented actor → recipient. The individual releases have separate user indices. The `all` files share an index used to align the two largest weakly connected components for cross-layer inference and to reproduce the pilot’s time split.
