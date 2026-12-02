# Who Talks Across the Divide?

Network Science HS26 final project at the University of Zurich. The study asks how often Bluesky users with independently documented positions on the same proposition interact across those positions through replies, quotes, and reposts. The repository provides release verification, a format audit, streaming Pass 1 extraction and reconciliation, and offline tests for classification and directed mixing counts. See [analysis_plan.md](analysis_plan.md) for the provisional design.

Start with the [clean-machine rebuild guide](docs/REBUILD.md) for a fixture-only run or the full submission workflow on Windows or macOS.

## Team check-in on Monday 7 December

Read the [one-page handout](checkpoints/CP1_Handout_2026-12-07.pdf) and the [three-person walkthrough](checkpoints/cp1_talk.md). Review the [questions for the TA](checkpoints/cp1_decisions_to_ask.md) and use the [notes template](checkpoints/cp1_notes_template.md) to record the meeting. The team agreed on Monday with Shengliang Zhu by email. Confirm the time and meeting point with Harry.

One teammate independently codes 40 pilot posts across the two candidate topics. If both topics stay in scope, that teammate also codes 120 development accounts, 60 per topic, by Monday evening. The first batch uses the [stance codebook](docs/codebook_v0.md). Receive and return your coding files through the team's private channel. The [work plan](FINAL_PROJECT_PLAN.md) and [coding checklist](checkpoints/HARRY_TODO_1-8_DEC.md) describe later validation and the conversation sample.

## Data access

Obtain Failla and Rossetti's [Bluesky Social Dataset v3](https://doi.org/10.5281/zenodo.14669616) separately. Put the eight files in `Failla_Rossetti_v3/` under your external data root. Keep that directory read-only and use `derived/` alongside it for outputs. Only aggregate results belong in `results/`. Tests generate synthetic input in temporary directories. See [the data contract](docs/data_contract.md) for field meanings and limits.

## Run on Windows

The project uses CPython 3.12 and uv, with resolved versions in `uv.lock`. In PowerShell, from the repository root, run:

```powershell
$env:UV_CACHE_DIR = Join-Path $PWD '.uv-cache'
$env:PIP_CACHE_DIR = Join-Path $PWD '.pip-cache'
$env:WTAD_DATA_ROOT = 'D:/Network_Science_Data'
uv sync --locked
uv run pytest -q
uv run python -m wtad test
uv run python -m wtad test --all
uv run python -m wtad data
```

Alternatively copy `config/paths.example.toml` to `config/paths.local.toml` and edit `data_root`. `WTAD_DATA_ROOT` takes precedence. Paths relative to the repository root are supported. Set `WTAD_CODING_ROOT` to an absolute private writable directory outside the checkout when the archive is read-only. The stance and RQ2 workflows write under its `derived` subdirectory and continue reading archive inputs from `WTAD_DATA_ROOT`. The `.venv` interpreter can also run `python -m wtad test` directly after activation. `make test` skips tests marked `slow`. `make test-all` and CI run the full suite. `make data` verifies the release. `make rq2` runs the synthetic coding workflow. [Private coding and G2 commands](checkpoints/HARRY_TODO_1-8_DEC.md)

Run `python -m wtad rq3 --synthetic` to validate both held-out fold orders on synthetic data and save the results and figures. Run `python -m wtad rq3 --figures-only` to redraw the figures from the saved JSON. `make rq3` checks the real-run prerequisites.

Run the Twitter 2010 supporting benchmark with `make supporting` or `uv run python -m wtad supporting --s2` after downloading Conover et al. See the [S2 benchmark](docs/benchmark_s2.md) for the download and analysis commands. Use `python -m wtad supporting --s1 --synthetic` for the invented weekly series and `python -m wtad kappa-validation` for the coder agreement simulation.

Run `python -m wtad core --topic <frozen-topic>` or `make core CORE_ARGS="--topic <frozen-topic>"` for the RQ1 estimates, production nulls and versioned `results/sensitivity_<topic>.json`. The command uses the frozen plan, completed Pass 2 interfaces and evidence-based stance labels. The broad dictionary rebuild uses linked Pass 1 Parquet and the frozen production classifier. The human label-source and label-error rows use archived held-out returns. Both `core` and `supporting --s1` accept a private `--stance` Parquet and `--coverage-exclusions` with one private omission-account ID per line.

Before the blinded decision, Harry's account can run `python -m wtad dry-run --topic <topic> --random-labels --seed 20261209` to measure the RQ1 and RQ3 workload. It reads the two retained Pass 2 interfaces and writes only timing, peak memory, topology sizes and sampler diagnostics to `results/dry_run_<topic>.json`. The runtime projection covers the measured stages on the proxy cohort. See the [T19 report](docs/task_reports/T19.md) for commands and prerequisites.

After Harry records the dated blinded decision, use `python -m wtad rq1 --real` for the RQ1 estimates and production null references and `python -m wtad rq3 --real` for the bridge test. Run `python -m wtad rq2-sheets --topic <topic> --teammate <all-or-half>` to publish private templates and `python -m wtad rq2-eval --topic <topic>` to archive completed independent returns. `python -m wtad all --teammate <all-or-half>` resumes with the same approved RQ2 allocation, produces the core results and sensitivities, and refreshes the figures and result manifest. `python -m wtad figures` uses existing real results for the primary topic.

Run `python -m wtad results-manifest` after rebuilding report artifacts, then `python -m wtad check-report report/<file>.md` (or `.tex`). Write a displayed number followed immediately by its citation, such as `16.05{{res:rq1.pooled_pair_lpm.contrasts.reply_minus_repost.effect_pp|2}}` or `16.05\res{rq1.pooled_pair_lpm.contrasts.reply_minus_repost.effect_pp|2}`. The first path segment names the JSON file stem, and subsequent segments select object keys or zero-based array entries. Percent-encode literal dots in keys as `%2E`. Set decimal places per citation with `|2`, or set a document default using a line with `<!-- res-round: 2 -->` in Markdown or `% res-round: 2` in TeX. Values are rounded to nearest with ties away from zero and are compared in the units stored in JSON. The checker fails on mismatches, untagged matching numbers and manifest discrepancies. For older artifacts, the manifest identifies the inventory snapshot and file modification time when original generation metadata is unavailable.

`data` verifies all eight files against the pinned sizes and MD5 values. It also compares the output with `manifest.json` in the release directory if present. Use the following command to compare against a prior manifest, check Zenodo metadata, and write a fresh manifest. Replace `<prior-manifest>` with the path to your prior manifest, or omit `--reference-manifest` if you have none.

```powershell
uv run python scripts/download.py D:/Network_Science_Data/Failla_Rossetti_v3 --verify-only --check-publisher --reference-manifest '<prior-manifest>' --manifest D:/Network_Science_Data/derived/manifests/failla_v3_verified.json
```

A default downloader invocation requires `curl` and a writable destination for the release, resumable segments, and assembly. Use `--verify-only` for a release already held read-only.

The optional API timing collector is `scripts/collect_repost_timing_sample.py`. It reuses the seeded account draw from the first probe and stores request outcomes and repost timestamps under keyed pseudonyms. After the optional collection protocol is confirmed, run it with a new absolute directory under the external data root. The [rebuild guide](docs/REBUILD.md) documents the timing audit and the private sample files needed to reproduce it.

## Hardware and runtime

The target is a Windows 11 machine with 16 GB RAM and 12 logical CPUs. Plan for a roughly 22 GB release plus separate space for Pass 1 Parquet and DuckDB scratch. See the measured runs in [T2](docs/task_reports/T2.md) and [T3](docs/task_reports/T3.md).

## Pass 1 extraction and reconciliation

Set `UV_CACHE_DIR` and `WTAD_DATA_ROOT` as above. Pass 1 reads its two input SHA-256 values from `derived/manifests/failla_v3_t2_verified.json`. To create that file on a new machine, use the verify-only command above with that manifest destination.

```powershell
uv run --locked python -m wtad pass1 --limit-members 2000 --trial-suffix tthreee --workers 4
uv run --locked python -m wtad pass1-reconcile --limit-members 2000 --trial-suffix tthreee
uv run --locked python -m wtad pass2 --limit-members 2000 --trial-suffix tthreee
```

The trial writes tables and `pass1.log` to `derived/pass1_trial_2000tthreee/`. Omit both trial options for the full archive, which writes to `derived/pass1/`. The default worker count comes from `config/pass1.toml`. After an interruption, extraction validates the saved reuse key and replays the compressed stream to the first unfinished chunk. Completed chunks are reused across worker counts.

Reconciliation reads the finished chunks and independently streams `interactions.csv.gz`. It writes aggregate counts to `results/pass1_summary.json` and returns status 2 if the invalid-row rate exceeds the configured limit or a matched reference disagrees with its recorded author. Pass 2 reads the derived Parquet to build topical populations and write private coding sheets. Text, row-level IDs and quarantined bytes stay under `derived/`. [Data contract](docs/data_contract.md) · [T3e measurements and prefix results](docs/task_reports/T3e.md)

`python -m wtad cp1-brief` reads published aggregate JSON from the current checkout's `results/` and writes `checkpoints/cp1_brief.md`. Run it in the main checkout after Pass 2 publishes its full-scope files, or use `--results-dir <path-to-main-results>` from another checkout. Incomplete inputs produce marked placeholders and exit status 3. For a separate prefix handout, run `python -m wtad cp1-brief --demo` with prefix results to write `checkpoints/cp1_brief_demo.md`.

## Dependencies

- PyArrow streams batches and writes columnar Parquet intermediates.
- orjson parses timeline JSON, with a standard-library fallback.
- DuckDB performs disk-backed scans, joins, and aggregations.
- NumPy supports numerical arrays and seeded resampling.
- SciPy provides sparse matrices and statistical primitives.
- NetworkX supports graph validation and network measures on selected graphs.
- scikit-learn supports TF-IDF and held-out stance model evaluation.
- statsmodels supports statistical modelling and inference checks.
- Matplotlib generates figures from aggregate results.
- pytest runs the offline synthetic and downloader tests.
