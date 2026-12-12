# Rebuild the final results

Rebuild on 3 January for the 10 January submission. See sections 13 and 14 of
[the analysis plan](../analysis_plan.md).

## 1. Get the code and tools

Install Git and uv. In PowerShell check `curl.exe --version`. On macOS check `curl --version`.
[Install uv](https://docs.astral.sh/uv/getting-started/installation/)

Replace `REPO_URL` and `REVISION` with the group's repository URL and submission commit.
If you have the submission zip, extract it, open the folder, and run `git init` instead.

```sh
git clone REPO_URL wtad
cd wtad
git switch --detach REVISION
```

```sh
uv --version
uv python install 3.12.14
uv sync --locked --python 3.12.14
uv run --locked python --version
uv run --locked python -c "from shutil import copytree; copytree('results', '../wtad-baseline')"
```

The last command saves the baseline. Leave the original `results/` and `figures/` in place.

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
each step. If a step fails, read its error message. After fixing it, use `final --from STEP` with the step name in brackets.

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
| `follow-figures`, `topic-comparison.py`, and `results-manifest` publish the outputs | TIME? each |

## 4. Compare and log the results

```sh
uv run --locked python -m wtad compare-results --baseline ../wtad-baseline
```

`SAME` ignores generation blocks and measured run times and peaks. Floats can differ
by a relative tolerance of 1e-9. `DIFFERENT` shows up to five paths with both values.
`MISSING` and `NEW` show files that exist on one side only. All three give exit status 1.
Check input hashes and software provenance. Trace changes in estimates, intervals,
and counts back to the step that made them.

Log the revision, OS, Python version, hardware, checksum receipt, and step times.
Save the comparison output. Explain each difference you can trace and mark those still open.
To make the zip with a report, run `uv run --locked python -m wtad package --report PATH.pdf`.

## Communities and December 2026 live sample

After `follow-only`, use Claudio's private partition with
`uv run --locked python -m wtad follow-communities --topic TOPIC --communities PATH.csv`.
Add `--runs PATH.csv` if you have the ten-run file. Allow 4 to 11 minutes for
Israel–Palestine and 1 minute for Russia–Ukraine. On 12 December the ten-run file was
rebuilt from Claudio's notebook (networkx 3.7, same input order). Its ten modularity
values equal his exactly, and its highest-modularity run equals his partition.

In January, use the December database under the data root at `live_2026/sample.sqlite`.
During collection, harvest within Jetstream's retention window. Follows start
13 December UTC. Run the topic commands for `israel_palestine` and `russia_ukraine`.

```sh
uv run --locked --with websockets==15.0.1 python -m wtad live-harvest
uv run --locked python -m wtad live-follows --topic TOPIC
uv run --locked python -m wtad live-support --topic TOPIC
uv run --locked python -m wtad live-analysis --topic TOPIC
```

Check the `live_2026/` receipt against section 14.5. Analysis needs the full reaction
window and processed accounts. From 23 December UTC, add `--incomplete` to drop posts
that need a pending account. Allow TIME? for the live steps.
