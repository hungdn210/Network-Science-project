# Coder returns · December 2026

From `main` in PowerShell, use the same `WTAD_CODING_ROOT` as sheet issuance if it was set. Save the returned files from the private handoff in `derived/inbox/nicola/` or `derived/inbox/claudio/` under that coding root, or under the data root below. Keep one active file per stage and topic. Run each phase when its returns arrive. If a command exits nonzero, follow the table before continuing.

```powershell
$env:WTAD_DATA_ROOT = 'D:/Network_Science_Data'
$topics = 'israel_palestine', 'russia_ukraine'

# Friday 4 December · pilot
uv run --locked python -m wtad intake --person Nicola --stage pilot
uv run --locked python -m wtad intake --person Claudio --stage pilot
foreach ($topic in $topics) {
    uv run --locked python -m wtad stance-eval --stage pilot --topic $topic
    if ($LASTEXITCODE -ne 0) { break }
}

# Sunday 6 December · development and development reliability
uv run --locked python -m wtad intake --person Nicola --stage dev
uv run --locked python -m wtad intake --person Nicola --stage dev_reliability
uv run --locked python -m wtad intake --person Claudio --stage dev_reliability
foreach ($topic in $topics) {
    uv run --locked python -m wtad stance-eval --stage dev --topic $topic
    if ($LASTEXITCODE -ne 0) { break }
    uv run --locked python -m wtad stance-fit --topic $topic
    if ($LASTEXITCODE -ne 0) { break }
}

# Saturday 12 December · topicality
uv run --locked python -m wtad intake --person Nicola --stage topicality
foreach ($topic in $topics) {
    uv run --locked python -m wtad topicality-eval --topic $topic
    if ($LASTEXITCODE -ne 0) { break }
}
```

| Command | Expected private files under `derived/` |
| --- | --- |
| `intake` | `inbox/<person>/<sheet-stem>.completed.csv` and the received file under `inbox/<person>/_raw/<UTC timestamp>/`. `already canonical` means the completed file is ready. Validation failures write `<sheet-stem>.problems.csv` beside it. |
| `stance-eval` | `stance_keys/<pilot or dev_reliability>/<topic>/` with `pre_adjudication.csv`, `adjudication.csv`, `disagreements.csv`, `evaluation.json` (five- and three-label matrices) and `evaluation_receipt.json`. Phi Hung Nguyen uses the pilot review for DECISION 1 and records notes in `harry_note`. |
| `stance-fit` | `stance_keys/model/<topic>/threshold_proposal.toml` and `development.json`. |
| `topicality-eval` | `coding_returns/topicality_<topic>_evaluation.json` and `topicality_<topic>_receipt.json`. |

| Failure | Recovery |
| --- | --- |
| `Missing coding return` | Check the person, stage and topic in the filename and the inbox location. Recover the original from `_raw` after an interrupted intake, or obtain the return privately. |
| `Multiple coding returns` or a file matches several assignments | Use the filenames to identify the intended return. Preserve surplus copies in a private folder outside the active inbox. Consult Phi Hung Nguyen if the copies differ. |
| Missing or duplicate header, unreadable file, or unexpected cells | Ask the coder for a fresh CSV UTF-8 export of the original columns. |
| `blank_label`, `unknown_label`, `missing_id`, `extra_id`, `duplicate_id`, or evaluation requires complete labels | Review `.problems.csv` privately. Ask the coder to resolve the reported rows from the original sheet, preserve the earlier file outside the active inbox, and rerun intake. |
| No matching assignments, missing issued sheet, key or manifest, roster mismatch, inconsistent IDs, sampling probabilities or evidence | Check the person, stage and both roots. Restore the matching issued files, keys, manifest and roster from the original run. Use the same Pass 2 run for fitting and topicality evaluation. |
| Private storage, active writer, or output access error | Use the established private root, close the file in Excel, and wait for any other writer to finish before retrying. |
| `More development users labelled on both sides are required` | Tell Phi Hung Nguyen calibration is blocked and report the available label counts for the development decision. |
