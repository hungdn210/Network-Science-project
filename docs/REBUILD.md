# Rebuild the results

Nicola performs the independent clean-machine rebuild by Sunday 3 January. Use a fresh checkout of the submitted revision, or extract the code archive and the synthetic fixture into the same empty directory. Obtain the private submission separately through the course submission channel. The code and fixture can be used on their own to exercise the pipeline on invented data.

## Short version: rebuild the final results

The final analysis uses the follow network (`analysis_plan.md`, section 13). It needs no coding sheets, labels or private files. Do section 1, download the release and run `data`, `pass1 --workers 4`, `pass1-reconcile` and `pass2` as in section 3, and then run the commands under "Reproduce the results" in the [README](../README.md).

Compare the new files with the committed ones:

```sh
git diff --stat results/follow_*.json
git diff results/follow_only_israel_palestine.json
```

Only the `generation` block should change (time, commit and file hashes). The numbers should be the same. `follow-null` and `follow-null-exploratory` need about 8 minutes each per topic and use four processes. The rest of this guide covers the earlier design and the submission package.

## 1. Set up the environment

Install Git, uv and `curl` on Windows or macOS. The lock targets CPython 3.12. The archived full Pass 1 release used CPython **3.12.14**, so use that patch version for a full rebuild. uv can install it with `uv python install 3.12.14`. The commands below use the CLI directly. GNU Make is optional. On Windows, use PowerShell and `curl.exe` from the system `PATH`. On macOS, use Terminal. Keep checkout line endings as specified in `.gitattributes`.

Run `git --version`, `uv --version` and `curl --version` to confirm the tools are available. If you started from the two archives, run `git init` once in the code directory. The test suite and pipeline read Git provenance. An empty Git repository is sufficient. With a checkout, keep its existing Git metadata.

```sh
uv sync --locked
uv run --locked python --version
uv run --locked python -m wtad test
```

Run `uv run --locked python -m wtad test --env-matrix` to check test isolation. It runs the default suite twice with temporary data roots, first with a nonexistent path and then with a directory laid out like the release. Both runs must pass. The check uses no downloaded data and leaves the invoking shell's environment intact.

For the fixture, allow a few gigabytes for Python, wheels and their caches. The T20 synthetic targets took about 19 minutes in total, chiefly for the bridge simulation. For the full run, use an SSD with **at least 200 GB available** as a planning allowance for the download, assembly, extraction and Pass 2 scratch. The raw release is about 22 GB and the recorded full Pass 1 Parquet is about 30 GB. Use a machine with about **16 GB RAM** as the reference configuration. The initial full rebuild takes most of a working day before any reruns. Download time depends on the connection. Budget separately for the production nulls and sensitivity runs, which depend on the frozen topic and workload. [T20 fixture log](task_reports/T20.md#fresh-copy-log) · [T3e measurements and planning allowances](task_reports/T3e.md#full-run-after-merge) · [T4 measurements](task_reports/T4.md) · [T19 runtime projections](task_reports/T19.md#runtime-estimates)

| Recorded run | Elapsed |
| --- | ---: |
| T3e extraction, 20,000 members, one worker / four workers | 135.65 s / 46.71 s |
| T3e extraction, 2,000 members / prefix reconciliation against the full CSV | 15.47 s / 149.50 s |
| T4 prefix aggregate harness, then T3e prefix Pass 2 including file publication | 9.86 s / 6.32 s |
| Full Pass 1 extraction, recorded invocation | 5,652.14 s (1 h 34 min) |
| Full reconciliation | 3,178.27 s (53 min) |
| Full Pass 2 | 11,226.06 s (3 h 7 min) |

The full durations are from `derived/pass1/pass1_manifest.json` (`last_invocation_seconds`), `results/pass1_summary.json` (`reconciliation_seconds`) and `derived/pass2/pass2_manifest.json` (`elapsed_seconds`, also in `results/pass2_diagnostics_v0.json`). The prefix manifest is `derived/pass2_trial_2000tthreee/pass2_manifest.json`. The T20 log records the aggregate-only read used to verify the table. [T20 command and output](task_reports/T20.md)

## 2. Run the fixture from empty output directories

Keep the submitted `results/` and `figures/` as a reference. If the archives shipped with them, move both directories to a sibling reference directory before generating anything. Keep the reference `results/MANIFEST.json` there. Leave `WTAD_DATA_ROOT` and `WTAD_CODING_ROOT` unset for this exercise. The following commands are the same in PowerShell and Terminal.

```sh
uv run --locked python -m wtad rq1 --synthetic
uv run --locked python -m wtad rq2 --synthetic
uv run --locked python -m wtad rq3 --synthetic
uv run --locked python -m wtad stance --synthetic
uv run --locked python -m wtad supporting --s1 --synthetic
uv run --locked python -m wtad null-diagnostics --synthetic
uv run --locked python -m wtad kappa-validation
uv run --locked python -m wtad rebuild-check --manifest ../reference/results/MANIFEST.json --synthetic
```

`stance --synthetic` writes its reports to temporary storage and prints a summary. The other fixture targets write aggregate JSON or figures. The fixture check compares the SHA-256 of all seven `_synthetic.json` results and all nine `_synthetic` figures with the submitted manifest. Expect `7 expected results, 9 expected figures, 0 discrepancies` on the reference environment. The fixture validation targets run separately from the default suite and can take longer than a minute. If you have no submitted reference, run `uv run --locked python -m wtad results-manifest` to inventory the fixture outputs, then keep a copy of that manifest outside `results/` for the next rebuild.

## 3. Verify and extract the public releases

Choose a new writable data directory outside the code directory. The paths below assume sibling directories named `wtad-data`, `wtad-coding` and `submission`, with the last containing the privately supplied `private/` bundle. Fill in `TOPIC` with the approved primary topic key from the `G2 PRIMARY` line and `ALLOCATION` with the approved `all` or `half` from the frozen workflow. Use the same allocation for the entire run. If the fixture used another CPython patch release, run `uv sync --locked --python 3.12.14` now and check `uv run --locked python --version`.

PowerShell:

```powershell
$env:WTAD_DATA_ROOT = [IO.Path]::GetFullPath((Join-Path $PWD '../wtad-data'))
$env:WTAD_CODING_ROOT = [IO.Path]::GetFullPath((Join-Path $PWD '../wtad-coding'))
```

macOS Terminal:

```sh
export WTAD_DATA_ROOT="$(cd .. && pwd)/wtad-data"
export WTAD_CODING_ROOT="$(cd .. && pwd)/wtad-coding"
```

Download Failla–Rossetti v3 from the pinned Zenodo record with the included downloader. `--check-publisher` checks publisher metadata. Every downloaded file is checked against the pinned byte length and MD5, and its local SHA-256 is checked against the archived receipt. The downloader creates the destination and manifest parent directories and resumes segmented transfers. When starting from an already downloaded archive, append `--verify-only`. Wait for all eight `OK` lines and a zero exit status. Keep the verified release read-only after download.

```sh
uv run --locked python scripts/download.py ../wtad-data/Failla_Rossetti_v3 --check-publisher --reference-manifest ../submission/private/derived-tables/manifests/failla_v3_t2_verified.json --manifest ../wtad-data/derived/manifests/failla_v3_t2_verified.json
uv run --locked python -m wtad data
uv run --locked python -m wtad pass1 --limit-members 2000 --trial-suffix tthreee --workers 4
uv run --locked python -m wtad pass1-reconcile --limit-members 2000 --trial-suffix tthreee
uv run --locked python -c "from pathlib import Path; Path('results/pass1_summary.json').replace('results/pass1_summary_prefix.json')"
uv run --locked python -m wtad pass1 --workers 4
uv run --locked python -m wtad pass1-reconcile
uv run --locked python -m wtad pass2
```

The prefix replay generates the historical prefix reconciliation separately. For a report reference containing only the full result, start at `pass1 --workers 4`. If the analyst needs to recreate the T3e prefix Pass 2 audit, run `pass2 --limit-members 2000 --trial-suffix tthreee` before the full Pass 2. Extraction can resume with identical inputs and configuration. Investigate any reconciliation stop before proceeding. [Data contract](data_contract.md)

### Issue new coding sheets

Use the [frozen coder roster](../config/coders.toml) for replay. Nicola receives the pilot, development reliability, development training and topicality sheets. Claudio receives the pilot and development reliability sheets. Harry reviews the hand traces and repost text mismatches from the existing full Pass 2. On the approved machine, point `WTAD_CODING_ROOT` to the private root containing the original sheets and refresh the outboxes for the current handoff. [T25c handoff commands](task_reports/T25c.md)

```powershell
uv run --locked python -m wtad coding-outboxes --require-initial
if ($LASTEXITCODE -ne 0) { throw 'Outbox build failed' }
```

For held-out stance and RQ2, Nicola receives all sampled rows and Claudio receives an independently shuffled stratified half. Run `coding-outboxes` after generating held-out, supplementary verification or RQ2 sheets to refresh the private handoff folders. Send each coder only their own `derived/outbox/<person>/` folder and have them send the completed CSVs to Harry through the same private channel. Harry files them under their original filenames in `derived/inbox/<person>/`. Keep the source templates, keys and receipts in the analyst's private workspace. Copy only aggregate `evaluation.json` files or `topicality_<topic>_evaluation.json` into published results.

Legacy `harry.csv` and `teammate.csv` returns, including `.completed.csv` variants, are accepted as coder A and coder B with a warning. With the original sample and keys active, place the files in the assigned person's `derived/inbox/<person>/<stage>/<topic>/` folder or restore the original legacy stage folders. Each return must match the display IDs of its original sample.

## 4. Restore the frozen private inputs and rebuild the report

The submission owner supplies `private/manifest.json` and the files it lists. These contain the frozen derived interfaces, original coding exports with text and notes removed, and the frozen API timing records. Retained Parquet and keys use pseudonyms from the pinned published archive and masked display tokens. API rows use separate keyed digests. The recipient needs no platform handles, DIDs, post text, key secrets or live API credentials. Keep the reference bundle read-only and restore its members into the private working roots. The local archive-derived text created by Pass 1 stays on the rebuild machine in its private data directory.

The inventory has a `schema_version` of `1` and a `files` object keyed by paths relative to `private/`. Each entry has `bytes` and a lowercase SHA-256 `sha256`. On a submission copy that still holds its original public results, run `uv run --locked python -m wtad package --dry-run --staging-dir ../submission --report-source report/final.md`. Use the actual submitted report source if it has another name. Keep `--allow-draft` for testing draft packaging. The command reads the staged inputs and prints the archive inventory and uncompressed byte totals. It does not create archives. The limits used for this project are 100 MiB code, 2 GiB private and 10 MiB fixture. Confirm service upload limits separately at submission.

| Private path | Content and destination |
| --- | --- |
| `derived-tables/manifests/failla_v3_t2_verified.json` | Frozen download receipt. Leave this copy in place for the checksum and provenance commands. |
| `derived-tables/pass2/` | Frozen full `pass2_manifest.json` plus both topics' `interactions_*.parquet` and `users_*.parquet`. After regenerating the public Pass 2 audit, restore these files together into `wtad-data/derived/pass2/` to match the hashes used by the annotations. |
| `derived-tables/stance_keys/model/<topic>/` | Approved `stance_<topic>_tfidf_logreg.parquet` and `predictions.json`. Restore under `wtad-coding/derived/stance_keys/model/<topic>/`. |
| `annotations/stance_keys/`, `annotations/stance_sheets/` | Original `sample.json` files, key CSVs, pre-adjudication snapshots and any required completed label CSVs. Copy these directory trees under `wtad-coding/derived/`. Preserve original column names, row order and key CSV bytes. Clear the `text` field of completed sheets before packaging. |
| `annotations/inbox/<person>/` | Named stance or topicality returns needed to replay an evaluation. Restore under `wtad-coding/derived/inbox/<person>/`. Clear each `text` field before packaging. |
| `annotations/rq2_keys/`, `annotations/rq2_sheets/` | `sample.json`, both coder keys, `pre_adjudication.json` with each `notes` value blank, and the original blank sheet headers. Copy these trees under `wtad-coding/derived/`. Include both coder files even if the blank sheet CSVs contain only headers. |
| `annotations/coding_returns/` | The original Pass 2 receipt and the archived topicality key per topic. Include a completed CSV with the text field blank for legacy returns. Restore under `wtad-coding/derived/coding_returns/`. |
| `api-samples/*.csv` | Frozen request-level and record-level sample rows, typically `random_baseline_requests.csv` and `random_baseline_records.csv`. Use `account_key` and `request_status` in the request table. Use `account_key`, `record_key`, `layer` and `in_window` in the records table. Optional fields are `subject_key`, `recovery_status`, `retrieved_at_utc`, `created_at_utc`, `subject_created_at_utc`, `record_time_utc`, `subject_time_utc`, `clock_difference_seconds` and `lag_seconds`. Use lowercase `yes` or `no`, `ok`, `empty` or `error`, and `recovered` or `missing` for the respective flags. Tokens must use a prefix such as `account_` followed by a 64-character lowercase hex digest. |

Include any completed `verify_0001` and later verification stages with the other stance coding stages. Preserve each sample manifest, the two keys and the pre-adjudication snapshot. Clear post text from any included completed CSV as for other stance returns.

Once the inventory is verified, these commands restore the native replay files into the sibling work directories on either OS. Run them after the full `pass2` command has published its fresh public audit.

```sh
uv run --locked python -c "from shutil import copytree; copytree('../submission/private/derived-tables/pass2', '../wtad-data/derived/pass2', dirs_exist_ok=True)"
uv run --locked python -c "from shutil import copytree; copytree('../submission/private/derived-tables/stance_keys', '../wtad-coding/derived/stance_keys', dirs_exist_ok=True); copytree('../submission/private/annotations', '../wtad-coding/derived', dirs_exist_ok=True)"
```

Use this sequence after restoring the inputs. Substitute the actual frozen values for `TOPIC` and `ALLOCATION` each time. Run the topicality command for every reported topic. Run the stance stages for each topic and stage that contributes a reported result. Keep stdout from private commands in the private work area.

```sh
uv run --locked python -m wtad.release_gap --data-root ../wtad-data --coverage-exclusions ../wtad-coding/derived/diagnostics/release_omission_accounts.txt
uv run --locked python scripts/plot_release_gap.py results/release_gap.json figures/release_gap_monthly.png
uv run --locked python scripts/report_data_provenance.py ../submission/private/derived-tables/manifests/failla_v3_t2_verified.json
uv run --locked python -m wtad topicality-eval --topic TOPIC
uv run --locked python -m wtad stance-eval --topic TOPIC --stage pilot --publish
uv run --locked python -m wtad stance-eval --topic TOPIC --stage dev --publish
uv run --locked python -m wtad stance-eval --topic TOPIC --stage heldout --publish
uv run --locked python -c "from shutil import copyfile; copyfile('../wtad-coding/derived/coding_returns/topicality_TOPIC_evaluation.json', 'results/topicality_TOPIC.json')"
uv run --locked python -m wtad all
uv run --locked python scripts/download_conover.py
uv run --locked python scripts/download_conover.py --verify-only
uv run --locked python -m wtad supporting --s2
uv run --locked python scripts/api_timing_audit.py ../submission/private/api-samples/random_baseline_requests.csv ../submission/private/api-samples/random_baseline_records.csv
```

`all` checks the frozen stance branch, resumes the original primary-topic reaction sample, and rebuilds the core results and RQ3 for the selected topics. It draws figures and refreshes the result manifest. With GNU Make, the equivalent is `make all`. Use `--teammate` to replay an existing sample whose allocation differs from the configuration. The stance evaluation commands publish topic- and stage-specific aggregates. If the final report includes S1, run `uv run --locked python -m wtad supporting --s1 --topic TOPIC --coverage-exclusions ../wtad-coding/derived/diagnostics/release_omission_accounts.txt` on the primary topic. The [T26b handoff](task_reports/T26b.md#real-data-commands-for-claude) also covers rebuilding the follow-only branch, publishing the G2 receipts and rendering Results from the saved aggregates.

After archiving both original held-out returns, run `python -m wtad stance-verify --topic TOPIC` to check the verified minority count and both precision estimates. The gate uses full-sample weights for Nicola and two-phase overlap weights for Claudio. If the count is short, add `--next-batch-size 25` to generate both blind sheets for up to 25 additional eligible users. Run `coding-outboxes` and collect both returns in the coders' inboxes under the issued names before rerunning the verification command. Each account contributes at most once. The held-out precision denominator stays fixed across batches. The private aggregate receipt lives at `derived/stance_keys/heldout/TOPIC/verification/minority_verification.json`. Production RQ1 includes the check when the held-out snapshot and canonical predictions are available. During a tie, verify both sides.

## 5. Compare the fresh outputs

Keep the submitted manifest and the submitted JSON in the sibling `reference/results/` tree. Use that manifest as the baseline, even if `all` generated a local manifest. Rerun `results-manifest` after all supporting results and figures are in place.

To refresh the CP1 design C feasibility figures, run `uv run --locked python -m wtad follow-index`, then run `uv run --locked python -m wtad proximity --topic TOPIC` for each topic. Each proximity run registers its public `results/proximity_feasibility_<topic>.json` in `results/MANIFEST.json`. Run `uv run --locked python -m wtad cp1-brief` to render the new counts in the handout.

To add the deduplicated follow edge count to an existing feasibility aggregate, use `uv run --locked python -m wtad proximity --topic TOPIC --aggregate-only`. The command verifies the index manifest hash and refreshes the public aggregate and its manifest entry.

```sh
uv run --locked python -m wtad rebuild-check --manifest ../reference/results/MANIFEST.json
uv run --locked python -m wtad results-manifest
uv run --locked python -m wtad check-report report/final.md
```

By default, `rebuild-check` checks SHA-256 for every manifest result JSON and reports `MATCH`, `MISSING`, `CHANGED` and `UNMANIFESTED`. It exits 1 for a discrepancy. Repeated `--only FILE.json` selects a documented subset, and `--synthetic` selects the fixture results and figures. Fresh provenance, elapsed times and memory peaks can legitimately change byte hashes in the full rebuild. Compare the submitted and rebuilt JSON at the cited field paths and investigate every remaining estimate, interval and denominator discrepancy. `check-report` tests the displayed report numbers, with their declared rounding, against the rebuilt JSON and checks the rebuilt result and figure inventory. Record both outputs and the disposition of each discrepancy in the team's rebuild log. Include the revision, OS and hardware. Keep the original baseline available for review.
