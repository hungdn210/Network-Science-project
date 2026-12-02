# T3e · Invalid rows, parallel extraction and Pass 2 fixes

All release runs in this report are **prefix only**. The 20,000-member comparison produced 80 identical Parquet files per run and measured a **2.90×** extraction speedup with four workers. The 2,000-member run completed extraction, reconciliation and Pass 2, including the private `DEMO_prefix` sheets. The full pass was not started.

Commands ran in PowerShell from `D:/projects/wtad_T5_work` with the integration copy's `.venv`.

```powershell
$env:UV_CACHE_DIR = 'D:/projects/wtad_T5_work/.uv-cache'
$env:WTAD_DATA_ROOT = 'D:/Network_Science_Data'
Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue
uv run --locked python -c 'import sys; print(sys.executable)'
```

```text
D:\projects\wtad_T5_work\.venv\Scripts\python.exe
```

## Invalid line and publisher behavior

The diagnosis streamed the gzip tar with the production `archive_members` iterator and selected physical line 1,061 in regular timeline member 1,061,093. The capture is `D:/Network_Science_Data/derived/diagnostics/t3e-invalid-row.bin`. The diagnostic script and capture are both in that private directory.

```powershell
.venv/Scripts/python.exe -u D:/Network_Science_Data/derived/diagnostics/t3e-diagnose.py
```

```text
line length: 554
UTF-8 succeeded
orjson JSONDecodeError unexpected character, expected ':' after key: line 1 column 255 (char 254)
json JSONDecodeError Expecting ':' delimiter: line 1 column 255 (char 254)
append_row JSONDecodeError Expecting ':' delimiter: line 1 column 255 (char 254)
```

The 554 bytes include the trailing LF. A structural scan using `json.JSONDecoder().raw_decode` decoded the key `langs` beginning at character offset 247. The next non-whitespace character at offset 254 fails the required colon check. The decoder therefore reaches no language value or field-type check. The pre-T3e extractor surfaced the standard-library exception only as its generic invalid-row error.

The diagnostic script read `scripts.tar.gz` and printed the handlers. Running each handler's parse expression against the capture returned the same `JSONDecodeError`, `Expecting ':' delimiter`.

| Publisher script | Parse and outcome for this line |
| --- | --- |
| `clean_data.py`, lines 107 and 117–129 | Increments `total_lines`, decodes UTF-8 and calls `json.loads`. Its JSON handler prints a skip message, increments `bad_lines` and continues before any cleaning or output. This script ordinarily consumes the pre-release crawl format. |
| `interactions.py`, lines 41–54 and 62–65 | `json.loads(line.strip())` raises. The JSON handler prints the error, increments `badlines` and continues. The line produces no interaction CSV row. |
| `add_sentiment.py`, lines 66–83 | The same parse raises. Its exception handler prints the error, increments `bad_lines` and continues before reading fields or writing a sentiment-annotated line. |

### Policy

Pass 1 counts physical lines and quarantines each decode or schema failure in its chunk of `invalid_rows/`. The private record holds the member ordinal and name, physical row number, exception class and message, byte length, SHA-256 and exact line bytes. The manifest records both accepted and invalid counts and the exception breakdown. Reconciliation independently groups the quarantine by exception class and compares the total with the manifest.

A parseable wrong-type row is quarantined under `RowSchemaError`. `UnicodeDecodeError` identifies invalid UTF-8 and `JSONDecodeError` identifies malformed JSON. Quarantining the whole row avoids inventing a field value or admitting an action with modified meaning. The publisher's bad-line handlers apply to parsing. Its downstream scripts assume specific field types outside those handlers, for example `clean_data.py` uses text in a regex and `add_sentiment.py` calls `len(langs)`. `interactions.py` can emit a CSV row for a parseable object whose malformed field it never reads. That case can appear as a residual in reconciliation.

`max_invalid_rows_per_million = 10` allows up to 0.001% of all input lines in the requested scope. At the published full count, this allows roughly 2,355 isolated failures while surfacing systematic corruption. Reconciliation returns status 2 when the rate strictly exceeds the limit. Extraction still completes so the quarantine and measured denominator are available. Source, archive and writer failures propagate as run failures.

A private one-member replay inserted the captured line between two synthetic rows with `tests.test_pass1.prepare(..., invalid_lines=...)` and read back `invalid_rows` with PyArrow.

```text
Original bytes and SHA-256 preserved: True
Quarantine classes: {'JSONDecodeError': 1} continued after quarantined line: True
```

## Schema and Pass 2

- `actions` adds `source_post_id`, `member_ordinal` and `row_in_member`. Pass 2 reads those columns directly for deduplication, evidence-copy exclusion, traces and the interaction interface. The test reverses physical action order within every fixture chunk before running Pass 2.
- `posts.text_sha1` is binary SHA-1 over NFC text with CRLF and CR converted to LF. Case and other whitespace are preserved. Every string is hashed, including the empty string. A null or absent text value has a null hash. This makes `repost_carried_text_hash/` redundant and replaces it.
- To preserve mismatch classification and exact text in traces, `other_text/` holds repost-carried strings and blank authored strings by archive address. `authored_text/` gains the same address for disambiguating repeats. `posts.langs` supplies the language list in the traces.
- Pass 2 verifies its pass-1 key against the derived verification manifest. The repost check joins each source and resolved original to the hashes from `posts`. It fetches derived text for unequal comparable hashes and hand traces. The end-to-end test moves the raw fixture directory away and makes raw-path opens and stats fail the test.
- For each threshold `k`, the primary deciding number filters retained reactions by both actor and target-author evidence. The secondary filters by actor evidence. It counts target posts reached by reply and repost, and by all three layers, for all dates and with the final 14 target-publication days removed. The synthetic fixture gives different counts for the two definitions.

[Full Parquet contract](../data_contract.md)

## Byte identity, throughput and memory

The fixture test injects malformed JSON, an invalid UTF-8 line and a parseable row whose `text` is a list. It checks the exact bytes, SHA-256, exception class, ordinals, accepted and invalid counts, and status 2. It kills a three-worker run after the first checkpoint and before the second. The two-worker restart preserves the first chunk's modification times and rebuilds the incomplete chunk. All eight tables across three chunks are byte-identical to both a fresh one-worker run and a fresh three-worker run.

```powershell
uv run pytest -q tests/test_pass1.py tests/test_pass2.py --durations=6
```

```text
5.26s call     tests/test_pass1.py::test_parallel_invalid_rows_and_killed_writer_restart
3.35s call     tests/test_pass2.py::test_prefix_end_to_end_with_diagnostics
19 passed in 21.48s
```

The benchmark harness in `derived/diagnostics/t3e-benchmark.py` ran the following commands consecutively. It compared the relative-path inventories and computed SHA-256 from each file on both sides. The output and all 80 file digests are in `derived/diagnostics/t3e-benchmark.txt` and `t3e-parquet-sha256.json`.

```powershell
.venv/Scripts/python.exe -u D:/Network_Science_Data/derived/diagnostics/t3e-benchmark.py
# The harness runs:
uv run --locked python -m wtad pass1 --limit-members 20000 --trial-suffix teone --workers 1
uv run --locked python -m wtad pass1 --limit-members 20000 --trial-suffix tefour --workers 4
```

```text
prefix: 1,952,693 posts, 0 invalid rows, 20,000 members, 135.65 seconds
prefix: 1,952,693 posts, 0 invalid rows, 20,000 members, 46.71 seconds
SHA-256 matches for 80/80 Parquet files: {'actions': 10, 'authored_text': 10, 'authored_text_candidates': 10, 'invalid_rows': 10, 'other_text': 10, 'posts': 10, 'random_text_sample': 10, 'row_fingerprints': 10}
Parallel speedup: 2.904x
```

| Workers | Extraction elapsed | Command wall time | Peak summed working set | Parquet bytes |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 135.65 s | 137.33 s | 272,224,256 bytes (260 MiB) | 256,918,115 |
| 4 | 46.71 s | 47.38 s | 963,055,616 bytes (918 MiB) | 256,918,115 |

The Windows sampler queried process working sets about every 50 ms and took the largest simultaneous sum for the CLI process tree, including the `uv` launcher. Summed working sets can include shared pages more than once and sampling can miss brief peaks. The four-worker run had up to eight processes including launchers and helpers. The archive reader stages whole members in chunk-sized temporary tars. The default of four workers leaves CPU headroom on the workstation and allows at most four chunks in flight. Workers write Parquet in the staging directory, and the driver publishes the files and marker in archive order. Physical input lines and bytes determine row-group boundaries in both modes. Group flushes occur at 65,536 physical lines or after 32 MiB of input, with room for the line that crosses the byte limit. Completed chunks are skipped when replaying the archive. The `--workers` override is outside the reuse key. Edits to the hashed configuration files still change the key.

Reading only `TarInfo.size` for the first 20,000 members yielded a largest member of 33,188,453 bytes and an estimated 510,292,480 bytes for the four largest uncompressed chunk spools combined. The full run uses the same queue and group limits. Plan on **1–2 GB** of total working set for four workers, with the actual peak sensitive to the size and content of unusually large lines.

## 2,000-member rerun, prefix only

```powershell
uv run --locked python -m wtad pass1 --limit-members 2000 --trial-suffix tthreee
uv run --locked python -m wtad pass1-reconcile --limit-members 2000 --trial-suffix tthreee
uv run --locked python -m wtad pass2 --limit-members 2000 --trial-suffix tthreee
```

```text
prefix: 230,328 posts, 0 invalid rows, 2,000 members, 15.47 seconds
prefix: 230,328 posts, 152,728,104 CSV rows, 149.50 seconds
Invalid rows: 0 of 230,328 ({})
Prefix only: validated pass-1 reuse key 85df33a975993e1afe6562635af05ad8eb18b1a7d7ae5e1c591fca2efd3e436d across 1 chunks
post_index: 0.55 s
target_joins: 0.32 s
text_populations: 3.43 s
attrition_and_feasibility: 0.19 s
coding_sample: 0.30 s
repost_hash_check: 0.13 s
hand_trace: 0.12 s
prefix only: 146,805 candidates, 6.32 seconds
```

The pass-1 manifest reports 30,236,091 Parquet bytes. Reconciliation counted 165,950 authored hashes and 64,378 repost hashes, including 5,468 hashes of empty strings across both. There were 146,377 interaction rows comparable to the CSV for the prefix's users, with zero differences in either direction. Neither stop condition fired. [Prefix reconciliation](../../results/pass1_summary.json)

### Target joins, cleaning and repost hashes, prefix only

Overall and within-window joins have the same counts. All resolved clean reposts have comparable hashes. A derived-only DuckDB count over `action_states` and `post_index` returned `(29, 1, 29)` for clean resolved reposts, empty original hashes and matching pairs, respectively. All missing-hash and mismatch classes were zero. [Diagnostics](../../results/pass2_diagnostics_v0.json)

| Layer | Candidates | Resolved | Resolved % | Author mismatch | Repost-only ID | ID absent | Collision | Missing ID |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Reply | 75,168 | 10,936 | 14.5487% | 0 | 0 | 64,232 | 0 | 0 |
| Quote | 7,259 | 1,560 | 21.4906% | 0 | 0 | 5,699 | 0 | 0 |
| Repost | 64,378 | 29 | 0.0450% | 0 | 0 | 64,349 | 0 | 0 |

The run removed 1,368 exact duplicate post rows. It found zero post collisions and zero invalid post IDs. After target resolution, it removed 10,879 self-replies and 1,554 self-quotes. Source ID cleanup removed zero further candidates. The candidate flags include 428 dual actions in each of reply and quote, and 4,516 inherited-reply and 7,792 inherited-quote flags in repost.

### Dictionaries and attrition, prefix only

The dictionary frame contains 81,881 unique English-tagged authored posts. The strict dictionaries anchor the target population. The evidence split reserved 113 distinct posts and found zero additional exact text copies. [Dictionary and evidence diagnostics](../../results/pass2_diagnostics_v0.json)

| Tier | Israel–Palestine | Russia–Ukraine | Overlap |
| --- | ---: | ---: | ---: |
| Strict | 356 | 40 | 3 |
| Broad | 687 | 156 | 49 |
| Pass 1 superset | 763 | 178 | 64 |

Each cell below is events / distinct source accounts / distinct target accounts. The two topics share these counts. Stage 6 and all later stages had zero events, participants and pairs for every threshold. [Israel–Palestine attrition](../attrition_v0_israel_palestine.md) · [Russia–Ukraine attrition](../attrition_v0_russia_ukraine.md)

| Stage | Reply | Quote | Repost |
| --- | ---: | ---: | ---: |
| Raw candidates | 75,168 / 1,164 / 16,865 | 7,259 / 343 / 3,136 | 64,378 / 1,018 / 18,595 |
| Valid targets | 10,936 / 498 / 498 | 1,560 / 142 / 143 | 29 / 14 / 14 |
| After removing self-edges | 57 / 14 / 14 | 6 / 5 / 4 | 29 / 14 / 14 |
| After post ID cleanup | 57 / 14 / 14 | 6 / 5 / 4 | 29 / 14 / 14 |
| Usable date and language | 48 / 8 / 8 | 4 / 3 / 3 | 26 / 11 / 12 |
| Strict target match and all later stages | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |

### Deciding number, prefix only

Target counts appear as replies and reposts / all three layers. The final 14 days start on 5 March 2024. The common-cohort account counts are zero throughout. [Deciding-number JSON](../../results/deciding_number_v0.json)

| Topic | k | Proxy-labellable accounts | Both endpoints, all dates | Both endpoints, earlier dates | Actors only, all dates | Actors only, earlier dates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Israel–Palestine | 1 | 21 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Israel–Palestine | **3** | **7** | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Israel–Palestine | 5 | 4 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Russia–Ukraine | 1 | 6 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Russia–Ukraine | **3** | **0** | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Russia–Ukraine | 5 | 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

### Private interfaces and sheets, prefix only

The run wrote the four private interfaces and manifest under `D:/Network_Science_Data/derived/pass2_trial_2000tthreee/`. The demonstration CSVs are under `coding_sheets/DEMO_prefix/` and the separate keys under `coding_keys/DEMO_prefix/` within that run directory. Parquet metadata and CSV row counts confirmed the following contents. [Selection sizes and output bytes](../../results/pass2_diagnostics_v0.json)

| Output | Israel–Palestine | Russia–Ukraine |
| --- | ---: | ---: |
| Interaction interface rows | 0 | 0 |
| User interface rows | 21 | 6 |
| Strict coding draws | 100 | 40 |
| Broad-only draws | 100 | 100 |
| Superset-only draws | 77 | 24 |
| Random draws | 100 | 100 |
| Topicality sheet rows and matching key rows | 377 | 264 |
| Hand traces | 3 | 3 |

Each topic has a dual-action quote, its companion reply and an inherited-reply repost in its traces. The mismatch sheet has a header and zero examples. All coding responses are blank for review.

## Full run after merge

Run from the merged checkout using its own cache and environment. Review the full reconciliation before launching Pass 2. This PowerShell sequence stops after either nonzero exit.

```powershell
$env:UV_CACHE_DIR = Join-Path $PWD '.uv-cache'
$env:WTAD_DATA_ROOT = 'D:/Network_Science_Data'
Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue
uv run --locked python -m wtad pass1 --workers 4
if ($LASTEXITCODE -ne 0) { throw "Pass 1 failed with exit status $LASTEXITCODE" }
uv run --locked python -m wtad pass1-reconcile
if ($LASTEXITCODE -ne 0) { throw "Reconciliation stopped with exit status $LASTEXITCODE" }
uv run --locked python -m wtad pass2
```

| Step | Time estimate | Disk above raw release | Memory planning |
| --- | --- | --- | --- |
| Pass 1 | 1.50 h scaled by compressed bytes, 1.57 h by input rows. Allow 2–3 h for different timeline sizes and CPU contention. | 31 GB projected Parquet. Allow 40 GB including staging. | 1–2 GB across the four-worker process tree. |
| Reconciliation | Allow 20–60 min for partitioning, joins and possible CSV residual processing. | Allow up to 40 GB of scratch above completed Pass 1. | DuckDB cap 3 GB. Allow 4 GB for the process and surrounding allocations. |
| Pass 2 | Allow 2–4 h. Scaling 6.32 s by the full-to-prefix post ratio gives 1.80 h before larger joins and spills. | Allow 100 GB scratch and spill. Phase A's 0.5–3 GB retained-output range remains provisional because the prefix retained zero interactions. | DuckDB cap 5 GB. Allow 7–8 GB for DuckDB, Arrow batches and process overhead. |

The extraction projection multiplies the 20,000-member output bytes by `235567116 / 1952693 = 120.64`. Its compressed-byte multiplier is `19479535201 / 167968768 = 115.97`. A CSV-only `count_csv` call measured 37.58 s for all 152,728,104 records. The 149.50 s prefix reconciliation included comparing individual CSV lines with the prefix users. The full run can compare global counts first. T3's forced prefix ID partition wrote 8,806,840 bytes, about 9 GB scaled by post count, and its synthetic 2-million-ID shard join took 2.54 s. The reconciliation planning range allows for writing and reading partitions and any CSV residual comparison. [T3 measurements](T3.md#runtime-memory-and-implementation)

The Pass 2 manifest reports a 166,707,200-byte process peak and 18,685,011 bytes of sampled scratch, with zero spill. The 100 GB allowance covers disk-backed action, post-index and repost joins and spill at full scale. The eight raw release files still have their read-only attribute. Both `derived/pass1/_run.json` and `derived/pass1/pass1_manifest.json` returned `False` under `Test-Path`.

## Tests

```powershell
uv lock --check
uv run pytest -q --durations=10
```

```text
Resolved 36 packages in 3ms
11.77s call     tests/test_nulls.py::test_pair_exact_states_symmetry_and_mean[swap-reducible]
6.73s call     tests/test_nulls.py::test_pair_exact_states_symmetry_and_mean[cycle]
5.95s call     tests/test_pass1.py::test_parallel_invalid_rows_and_killed_writer_restart
2.52s call     tests/test_nulls.py::test_pair_exact_states_symmetry_and_mean[hub]
2.43s call     tests/test_pass2.py::test_prefix_end_to_end_with_diagnostics
2.16s call     tests/test_nulls.py::test_pair_exact_states_symmetry_and_mean[four]
2.07s call     tests/test_nulls.py::test_event_exact_stub_weights_and_mean[four]
2.01s call     tests/test_nulls.py::test_event_exact_stub_weights_and_mean[hub]
1.74s call     tests/test_nulls.py::test_event_exact_stub_weights_and_mean[cycle]
1.73s call     tests/test_nulls.py::test_event_exact_stub_weights_and_mean[repeated-stubs]
80 passed in 63.35s (0:01:03)
```

## Merge inventory

The integration copy has an unborn Git branch with zero objects and no indexed files. The complete pre-T5 snapshot was unavailable in this working copy. The T3e list comes from hashing the 69 files enumerated by `git --no-optional-locks -c core.excludesFile= ls-files --others --exclude-standard` before edits and comparing that inventory with the final bytes. The comparison returned 20 modified files, two additions and zero removals. The earlier T5 and T4 phase A entries come from their reports, the available baseline hashes and file timestamps.

| Area | Verified T3e changes and additions |
| --- | --- |
| Configuration and entry points | `README.md`, `config/pass1.toml`, `src/wtad/cli.py`, `src/wtad/config.py` |
| Extraction and reconciliation | `src/wtad/pass1.py`, `src/wtad/pass1_state.py`, `src/wtad/pass1_text.py`, `src/wtad/pass1_reconcile.py` |
| Pass 2 | `src/wtad/pass2.py`, `src/wtad/pass2_tables.py`, `src/wtad/pass2_sheets.py` |
| Tests | `tests/fixture/generate.py`, `tests/test_pass1.py`, `tests/test_pass2.py` |
| Contracts and reports | `docs/data_contract.md`, `docs/task_reports/T3e.md`, `docs/task_reports/T4.md` |
| Aggregates | `results/pass1_summary.json`, `results/attrition_v0_israel_palestine.json`, `results/attrition_v0_russia_ukraine.json`, `results/deciding_number_v0.json`, `results/pass2_diagnostics_v0.json` |

| Area | Earlier T5 and T4 phase A changes outside the T3e list |
| --- | --- |
| Dependencies and configuration | `pyproject.toml`, `uv.lock`, `config/nulls.toml`, `config/pass2.toml`, `config/dictionaries_v0.toml` |
| Source and tests | `src/wtad/nulls.py`, `src/wtad/null_config.py`, `src/wtad/null_diagnostics.py`, `src/wtad/null_reporting.py`, `src/wtad/pass2_text.py`, `tests/test_nulls.py` |
| Reports and synthetic diagnostics | `docs/dictionaries.md`, `docs/attrition_v0_israel_palestine.md`, `docs/attrition_v0_russia_ukraine.md`, `docs/task_reports/T5.md`, `results/null_diagnostics_synthetic.json`, `figures/null_diagnostics_synthetic.png`, `figures/null_diagnostics_synthetic.pdf` |

The new `results/pass1_summary.json` is the measured T3e prefix aggregate. It supersedes the missing aggregate recorded in T5 and omits the exact maximum released post ID. The private artifacts are under the derived data root.
