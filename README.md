# Who Talks Across the Divide?

Final project for Network Science, University of Zurich, autumn 2026. Phi Hung Nguyen, Nicola and Claudio.

**New here? Read [START_HERE.md](START_HERE.md)**, a short summary of the project and the first results.

When people react to a post on Bluesky, some reply and some repost. We ask where these reactions sit in the follow network.

- **RQ1.** Among reactions to the same post, how embedded are reply ties compared with repost ties? A tie is embedded if the two accounts follow many of the same accounts.
- **RQ2.** Is contact between distant parts of the follow network concentrated on a few bridging accounts, and do they keep this role on held-out data?

The main case is Israel–Palestine, and Russia–Ukraine is the comparison. The design and all deviations are in [analysis_plan.md](analysis_plan.md), section 13 and section 12.

## Run the tests

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 and the locked packages.

```sh
uv sync --locked
uv run --locked pytest -q            # about 3 minutes, no data needed
uv run --locked python -m wtad test --all   # adds the slow tests
```

## Reproduce the results

Download the Bluesky Social Dataset v3 (about 22 GB). Set `WTAD_DATA_ROOT` and save a copy of the committed `results/`
as `../wtad-baseline` before running the analysis.
[Dataset on Zenodo](https://zenodo.org/records/14669616)
[Full setup, checksum and timing instructions](docs/REBUILD.md)

```sh
uv run --locked python -m wtad final --dry-run
uv run --locked python -m wtad final
uv run --locked python -m wtad compare-results --baseline ../wtad-baseline
```

Resume a failed rebuild with `final --from STEP` using the step name from the listing.
The archive steps took about 6 hours on a 6-core desktop in the rehearsal of 24 December, and the
steps with private inputs about 4 hours more. [Rehearsal log](docs/rebuild_rehearsal_2026-12-24.md)

## What is where

| Folder | Content |
|---|---|
| `src/wtad/` | Code. The final analysis is in `follow_only.py` (RQ1, RQ2), `follow_null.py` (null model), and `follow_exploratory.py` and `follow_null_exploratory.py` (added checks). |
| `results/` | Aggregate results as JSON. `MANIFEST.json` lists and hashes them. |
| `figures/` | Figures made from `results/` |
| `report/final/` | Sections of the final report |
| `docs/` | Data contract, rebuild guide and task reports |
| `tests/` | Tests on invented data |

The repository holds no post text and no account or post IDs. These stay in the private data folder.

## Earlier design

The project first planned to label the political side of each account. Two coders agreed on too few accounts (26 and 33 of 60), so we used the follow network instead, as our plan had foreseen. The code for that design is still here. Its commands are in [docs/STANCE_WORKFLOW.md](docs/STANCE_WORKFLOW.md), and older drafts are in `report/draft/`.
