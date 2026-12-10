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

The source is the [Bluesky Social Dataset, version 3](https://doi.org/10.5281/zenodo.14669616) by Failla and Rossetti (about 22 GB). Download it into `Failla_Rossetti_v3/` in a data folder outside this repository. [docs/REBUILD.md](docs/REBUILD.md) gives the full steps and times.

```sh
export WTAD_DATA_ROOT=/path/to/data            # PowerShell: $env:WTAD_DATA_ROOT = 'D:/data'

uv run --locked python -m wtad data            # check the download
uv run --locked python -m wtad pass1           # read the archive (about 1.5 hours)
uv run --locked python -m wtad pass2           # select the topics (about 3 hours)
uv run --locked python -m wtad follow-index    # index the follow network
uv run --locked python -m wtad proximity --topic israel_palestine            # overlap scores

uv run --locked python -m wtad follow-only --topic israel_palestine          # RQ1 and RQ2
uv run --locked python -m wtad follow-null --topic israel_palestine          # null model, about 8 minutes
uv run --locked python -m wtad follow-exploratory --topic israel_palestine   # added checks
uv run --locked python -m wtad follow-null-exploratory --topic israel_palestine  # null for the other contrasts, 8 minutes
uv run --locked python scripts/verify_follow_only.py --topic israel_palestine  # independent check of the numbers
```

Repeat the `--topic` commands with `russia_ukraine`. Then draw the figures and list the results:

```sh
uv run --locked python -m wtad follow-figures
uv run --locked python -m wtad results-manifest
```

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
