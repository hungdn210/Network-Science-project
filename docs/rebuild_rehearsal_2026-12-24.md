# Rebuild rehearsal of 24 December 2026

Phi Hung Nguyen ran [REBUILD.md](REBUILD.md) from a fresh clone of the public repository, with a separate data
folder, to find problems before the clean rebuild of 3 January. This log follows section 4.

## Setup

| Item | Value |
| --- | --- |
| Source revision | `2353bd1414c0c752442990e0b40c097f6a0a2449`, clean tree (`git status --porcelain` empty) |
| OS | Windows 11 Home 10.0.26300 |
| Tools | uv 0.12.15, Python 3.12.14, `uv sync --locked` |
| Hardware | Intel Core i5-11400F (6 cores, 12 threads), 32 GB RAM, data folder on a 1 TB hard disk |
| Data | Failla–Rossetti v3, eight files checked against the publisher with `download.py --verify-only --check-publisher` |
| Checksum receipt | `failla_v3_t2_verified.json`, SHA-256 `a825dfb216fe717397e9969d59a3602b93f96e60711929f978a559f3c9ca8019` |
| December database | SHA-256 `7c55341f83a26e62b425b5df2a848626df41329cfda39a88d86144cfc3dabddc`, equal to `generation.database_sha256` of the baseline |

## Interruptions

The computer was restarted twice during `pass1-reconcile` (11:53 and 14:24 local time). Both times
`final` stopped with the message `Resume with --from pass1-reconcile`, and `final --from pass1-reconcile`
continued without running `pass1` again. Each killed run left a scratch folder
`derived/pass1/reconcile-…` (6.7 GB after 7 minutes). `pass1-reconcile` now removes such folders when
it starts.

## Step times without interruption

| Part | Time |
| --- | --- |
| Publisher and checksum checks | 2 min |
| `final`: `data` and `pass1` | 2 min and 93 min |
| `final`: `pass1-reconcile` and `pass2` | 21 min and 131 min |
| `final`: all later steps | 120 min, of which `comparison-null` 33 + 33 min and the all-retained null 17 + 10 min |
| `follow-communities` | 7 min (Israel–Palestine) and 1 min (Russia–Ukraine) |
| `live-support`, `live-analysis`, `live-exploratory` | Israel–Palestine under 1 + 59 + 12 min, Russia–Ukraine under 1 + 137 + 31 min |
| `live_gap_record.py`, `results-manifest`, checks of section 4 | Under 1 min each |
| Total | About 10 h 15 min |

The step table in [REBUILD.md](REBUILD.md) section 3 lists every step.

## Comparison with the baseline

Every step of sections 3 and 5 was run; no file was carried over from the baseline.

| Outcome | Files |
| --- | --- |
| `SAME` | 47, including all RQ1, RQ2, null, comparison, community and December results |
| `DIFFERENT` | 4: `attrition_v0_israel_palestine.json`, `attrition_v0_russia_ukraine.json`, `deciding_number_v0.json`, `pass2_diagnostics_v0.json` |
| `MISSING` or `NEW` | 0 |

The four `DIFFERENT` files differ only in the five code and configuration hashes under
`provenance.file_sha256`, because an earlier version of the pass2 code wrote the published files, and,
in `pass2_diagnostics_v0.json`, in the byte sizes of the four private parquet files. A read-only DuckDB
check (rows in one file but not the other, both ways, and the schema) found the parquet files identical
to the originals: 561,054 and 169,018 interaction rows, 84,761 and 39,375 user rows. No difference is
left open.

In `follow_communities_*.json` the hashes of the private partition, ten-run file, account keys, follow
file, configuration and proximity scores equal the baseline. The hashes of `follow_only`,
`interactions`, `pass2_manifest` and `plan` differ, as expected after a rebuild.

## Other checks

| Check | Result |
| --- | --- |
| Withheld `results/plain_overlap.json`, then `compare-results` | `MISSING plain_overlap.json`, exit status 1; file put back |
| Deleted figures written again | `Missing figures: none`; the rebuilt figures equal the committed ones byte for byte |
| `check-report` on the nine report files | 0 issues each |
| `package --dry-run` | Exit status 0 |
| Tests on a second fresh clone of the same revision | 383 passed; the 28 slow tests (`-m slow`) passed |
| `docs/attrition_v0_*.md` | Rewritten with Windows line endings; `git diff --ignore-cr-at-eol` is empty |
| Disk use | 22 GB release, 29 GB under `derived/` at the end, and a peak of 38 GB of `pass2` scratch under `derived/tmp/` |
