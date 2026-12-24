# Rebuild the final results

Rebuild on 3 January for the 10 January submission. See sections 13, 14 and 16 of
[the analysis plan](../analysis_plan.md).

## 0. What a rebuild can reproduce

| Results | Input | Who can rerun them |
| --- | --- | --- |
| All archive results of the `final` steps below, including `plain_overlap.json` | Public Failla–Rossetti v3 release on Zenodo | Anyone, with the disk space of section 2 |
| `follow_communities_*.json` | The communities owner's partition and ten-run CSV files (private account numbers) | The team, or a grader with the access of section 5 |
| `live_2026_*.json`, `live_2026_exploratory_*.json`, `live_2026_gap_fill.json` | The frozen December database `live_2026/sample.sqlite` (private, cannot be collected again) | The team, or a grader with the access of section 5 |
| Weekly archive ranges in plan section 16.4 | Nicola's analysis of 16 December. They are constants in `src/wtad/live/exploratory.py` until that script is added | The team, once the script is in the repository |
| The 15 older files listed in [rebuild_carried_over.txt](rebuild_carried_over.txt): stance-era gates, synthetic checks, the Twitter benchmark, the release gap and the data provenance | Their own commands, recorded in `results/MANIFEST.json` | Not part of this rebuild. They are carried over unchanged |

## 1. Get the code and tools

Install Git and uv. In PowerShell check `curl.exe --version`. On macOS check `curl --version`.
[Install uv](https://docs.astral.sh/uv/getting-started/installation/)

Replace `REPO_URL` and `REVISION` with the group's repository URL and submission commit.
If you have the submission zip, extract it, open the folder, and run `git init` instead.

```sh
git clone REPO_URL wtad
cd wtad
git switch --detach REVISION
git rev-parse HEAD > ../wtad-rebuild-revision.txt
git status --porcelain >> ../wtad-rebuild-revision.txt
```

The last two commands save the source revision for the log. The second must add nothing, which shows
that the tree is clean. If you start from the zip, write its SHA-256 into that file instead.

```sh
uv --version
uv python install 3.12.14
uv sync --locked --python 3.12.14
uv run --locked python --version
uv run --locked python -c "from shutil import copytree; copytree('results', '../wtad-baseline'); copytree('figures', '../wtad-baseline-figures')"
uv run --locked python -c "from pathlib import Path; keep = set(Path('docs/rebuild_carried_over.txt').read_text().split()); [p.unlink() for p in Path('results').glob('*.json') if p.name not in keep]; [p.unlink() for pattern in ('follow_*', 'network_degree_*') for p in Path('figures').glob(pattern)]"
```

The first of the last two commands saves the results and figures outside the output folders. The
second deletes every result and figure that a step below must write again: all result files except the
15 in `docs/rebuild_carried_over.txt`, the 28 `follow_*` figures and the 4 `network_degree_*`
figures. A skipped step then shows as missing in section 4 instead of passing with the old file.

## 2. Download and check the data

Use a private folder outside the code folder. The download is about 22 GB.
Plan for about 200 GB of free SSD space and 16 GB of RAM for the full run.
[Bluesky Social Dataset v3 on Zenodo](https://zenodo.org/records/14669616)

On Windows, set the data folder in PowerShell.

```powershell
$env:WTAD_DATA_ROOT = [IO.Path]::GetFullPath((Join-Path $PWD '../wtad-data'))
```

On macOS, set it in Terminal.

```sh
export WTAD_DATA_ROOT="$(cd .. && pwd)/wtad-data"
```

Use the downloader to fetch the release and check the publisher's checksums.
It checks each file's size and MD5 and saves a receipt with its SHA-256.
If you already downloaded the release into `Failla_Rossetti_v3/` under the
data folder, add `--verify-only` to check the files and write the receipt.
Wait for eight `OK` lines and a successful exit. Allow TIME? for download and checks.

```sh
uv run --locked python scripts/download.py ../wtad-data/Failla_Rossetti_v3 --check-publisher --manifest ../wtad-data/derived/manifests/failla_v3_t2_verified.json
```

## 3. Rebuild the archive analysis

```sh
uv run --locked python -m wtad final --dry-run
uv run --locked python -m wtad final
```

The first command lists the steps. The second runs them and prints minutes for
each step. After the steps it prints the steps that need private inputs (section 5). If a step fails, read its error message. After fixing it, use `final --from STEP` with the step name in brackets.

| Step | Time |
| --- | --- |
| `data` checks the downloaded files again | TIME? |
| `pass1` reads the archive with four workers | About 1 h 34 min |
| `pass1-reconcile` checks it against the publisher's CSV | About 53 min |
| `pass2` builds the two topic populations | About 3 h 7 min |
| `follow-index` builds the follow network index | TIME? |
| `proximity` scores pairs and `follow-only` runs RQ1 and RQ2 | TIME? each |
| `topic-overlap` and `network-description` describe the data | TIME? each |
| `follow-null` runs the main null | About 8 min for Israel–Palestine, 3 min for Russia–Ukraine |
| `follow-exploratory` runs the added checks | TIME? |
| `follow-null-exploratory --population cohort` runs the cohort null | About 8 min per topic |
| `follow-null-exploratory --population all` runs the all-retained null | About 22 min for Israel–Palestine, 11 min for Russia–Ukraine |
| `comparison-extract` extracts private comparison posts and reactions | About 1 min |
| `comparison` compares retained topic posts with other English posts | About 2 min for Israel–Palestine, 1 min for Russia–Ukraine |
| `comparison-null` runs the fixed-degree follow null on the paired comparison posts | About 30 min for Israel–Palestine, 19 min for Russia–Ukraine |
| `period-split` compares topic posts before and from 6 February 2024 | Under 1 min |
| `follow-bridge-matched` compares bridges within degree bins | TIME? |
| `follow-figures`, `topic-comparison.py`, `rq1_plain_overlap.py` and `results-manifest` publish the outputs | TIME? each |

## 4. Compare and log the results

Run the steps of section 5 first. Without access to their inputs, copy these seven files back from
the baseline and list them in the log as carried over: `follow_communities_israel_palestine.json`,
`follow_communities_russia_ukraine.json`, `live_2026_israel_palestine.json`,
`live_2026_russia_ukraine.json`, `live_2026_exploratory_israel_palestine.json`,
`live_2026_exploratory_russia_ukraine.json` and `live_2026_gap_fill.json`. Then run
`uv run --locked python -m wtad results-manifest` again, so that the manifest includes them before the
checks below. The comparison reports these files as `SAME`, because they are copies, so it checks only
the other files.

```sh
uv run --locked python -m wtad compare-results --baseline ../wtad-baseline
```

`SAME` ignores generation blocks, Git details in provenance blocks, and measured run times and peaks. Floats can differ
by a relative tolerance of 1e-9. `DIFFERENT` shows up to five paths with both values.
`MISSING` and `NEW` show files that exist on one side only. All three give exit status 1.
Check input hashes and software provenance. Trace changes in estimates, intervals,
and counts back to the step that made them.

To check that the comparison catches a skipped step, move one rebuilt file out of `results/` and run
the comparison again. It must report `MISSING` for that file and exit with status 1. Put the file back.

Check that every deleted figure was written again. The command must print `none`.

```sh
uv run --locked python -c "from pathlib import Path; old = {p.name for p in Path('../wtad-baseline-figures').iterdir()}; new = {p.name for p in Path('figures').iterdir()}; print('Missing figures:', sorted(old - new) or 'none')"
```

Check the report drafts and the package. Each draft must give 0 issues. Read the listed warnings
about numbers without a tag before you accept them.

```sh
uv run --locked python -m wtad check-report report/final/abstract.md --allow-warnings
uv run --locked python -m wtad check-report report/final/introduction.md --allow-warnings
uv run --locked python -m wtad check-report report/final/own_sample.md --allow-warnings
uv run --locked python -m wtad check-report report/final/methods_rq1.md --allow-warnings
uv run --locked python -m wtad check-report report/final/results_rq1.md --allow-warnings
uv run --locked python -m wtad check-report report/final/discussion.md --allow-warnings
uv run --locked python -m wtad check-report report/final/conclusion.md --allow-warnings
uv run --locked python -m wtad check-report report/final/author_contributions.md --allow-warnings
uv run --locked python -m wtad check-report report/final/supplement.md --allow-warnings
uv run --locked python -m wtad package --dry-run
```

Add the other section files when they exist. Do not check `report/final/README.md`: its example tag is
not a real source.

Log the revision, OS, Python version, hardware, checksum receipt, and step times.
Save the comparison output. Explain each difference you can trace and mark those still open.
The `results-manifest` step writes `results/MANIFEST.json` for the files in this folder. Because the
rebuild rewrites result files, it records a changed tree. The clean source revision is the one saved
in `../wtad-rebuild-revision.txt` in section 1. Keep that file with the log, and make the package from
this same folder, because `package` checks every result against the manifest.
To make the zip with a report, run `uv run --locked python -m wtad package --report PATH.pdf`.

## 5. Steps with private inputs

These inputs are private under plan section 14.7 and are deleted after grading. Before the
submission, the team agrees with the instructor how a grader can check these steps, for example
a run on the owner's machine while the grader watches, or access to a copy for the grading period.
Raw identifiers and follow lists never go on GitHub. Without access, copy the files of these steps
back from the baseline before section 4 and say so in the log.

**Communities.** This step needs, besides the two partition files, the private account keys
`accounts_israel_palestine.csv` and `accounts_russia_ukraine.csv` under
`derived/stance_keys/team_bundle_2026-12-10/` in the data folder, and the follow file
`derived/outbox/team_bundle_2026-12-10/claudio/follows_TOPIC.csv`. They are the files of the team
bundle of 10 December. The step records the SHA-256 of each input in the `generation` block of
`results/follow_communities_TOPIC.json`. Compare them with the same fields in `../wtad-baseline/`.
After `follow-only`, use Claudio's private partition and ten-run file:
`uv run --locked python -m wtad follow-communities --topic TOPIC --communities PATH.csv --runs PATH.csv`.
Allow 4 to 11 minutes for Israel–Palestine and 1 minute for Russia–Ukraine. On 12 December the
ten-run file was rebuilt from Claudio's notebook (networkx 3.7, same input order). Its ten
modularity values equal Claudio's exactly, and its highest-modularity run equals Claudio's partition.

**December sample.** The posts of 11 to 17 December 2026 cannot be collected again, so the frozen
database is the input. Work on a copy under the data root at `live_2026/sample.sqlite`. Before you
start, check that its SHA-256 equals `generation.database_sha256` in `../wtad-baseline/live_2026_israel_palestine.json`.
Do not run `live-harvest` or `live-follows` on the frozen copy, because they would add data. Run, for
`israel_palestine` and then `russia_ukraine`:

```sh
uv run --locked python -m wtad live-support --topic TOPIC
uv run --locked python -m wtad live-analysis --topic TOPIC
uv run --locked python -m wtad live-exploratory --topic TOPIC
```

Then write the gap record and the manifest:

```sh
uv run --locked python scripts/live_gap_record.py
uv run --locked python -m wtad results-manifest
```

`live-exploratory` refuses a score file from another topic, mode, database or plan, so run
`live-analysis` first. The published December results record the SHA-256 of the plan at the time of the
run. The plan has since gained the rows of 22 and 24 December in section 12 and a note at the end of section 16,
so a rebuild records a different plan hash. The comparison ignores this field; note both hashes in the log. Allow about 75 minutes for `live-analysis` and 25 minutes for
`live-exploratory` per topic on a laptop. The collection itself (`live-harvest` within the
stream's retention window, then `live-follows`) and the relay fill of the 17 December gap
(`scripts/backfill_relay_gap.py`) are recorded in the plan, section 12, and in
`results/live_2026_gap_fill.json`. They cannot be replayed, because the stream and the relay keep
only a few days.
