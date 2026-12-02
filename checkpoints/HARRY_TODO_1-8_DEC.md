# Harry's checklist · 1–8 December 2026

Shengliang Zhu agreed by email to the formal check-in on **Monday 7 December**. Confirm the time and meeting point with him. The pilot target on 2 December leaves time to resolve codebook questions before development coding. The development sheets for both topics are already available in private storage.

On the approved machine, set `WTAD_DATA_ROOT` to the archive root and `WTAD_CODING_ROOT` to an absolute, private writable folder outside the repository. The names below are relative to that folder's `derived/` directory. Preserve the existing archive. Only the analyst needs the keys. Each coder needs only their own copy.

| When | Harry | Teammate | Analyst follow-up |
|---|---|---|---|
| Tue 1 Dec, as soon as access is available | Confirm the independent coder and ask Shengliang for the time and meeting point on 7 Dec. Provide access to the original private sample folders as needed. | Confirm availability for the pilot, the development allocation and the Monday check-in. | Copy the existing pilot and development sheets with their matching keys to private working storage, preserving names and stage folders. Give each coder only their own sheets. |
| Wed 2 Dec evening, internal target | Open `stance_sheets/pilot/<topic>/harry.csv` for each topic. Fill `label` using [stance codebook v0](../docs/codebook_v0.md) and save as `harry.completed.csv` beside the template. | Do the same on `teammate.csv`, saving as `teammate.completed.csv`. | Run `python -m wtad stance-eval --stage pilot --topic <topic>` after both independent returns. Each coder has 40 minutes total. |
| By Sun 6 Dec, recommended schedule | In working copies of both `coding_sheets/topicality_<topic>.csv` files, fill `topical_yes_no` for 100 rows total. Use the [topicality instructions](../docs/dictionaries.md#coding-the-topicality-audit). Review one diagnostic row in each of the six `hand_trace_*.csv` files and the one `repost_text_mismatches.csv` row against the [data contract](../docs/data_contract.md). Record pass, discrepancy and follow-up in a private note. Reserve 50 min plus 21 min. | No topicality or hand tracing is assigned. | Run `python -m wtad cp1-brief` for aggregate context. Hand traces use human review. After all 800 topicality rows and 66 traces are complete by 12 Dec, run `python -m wtad topicality-eval --topic <topic>` once per topic. The evaluator expects each `topicality_<topic>.completed.csv`, its `topicality_<topic>_key.csv` and the original `pass2_manifest.json` under private `coding_returns/`. |
| After the pilot, design freeze Sun 6 Dec | Record the seven decisions in [the analysis plan](../analysis_plan.md). Confirm the codebook and allocation before bulk development coding. After approval, set the G2 rule status in `config/project.toml` to `frozen` and enter the actual dated design freeze in the plan. | Discuss pilot disagreements after both original returns are archived. | Check the freeze line and pending decisions. Keep learned numeric thresholds pending until 8 Dec. |
| Mon 7 Dec, CP1 at the agreed time | Bring the [CP1 brief](cp1_brief.md), available aggregate pilot evidence and the [questions for Shengliang](cp1_decisions_to_ask.md). Record attendance, feedback and decisions using the [notes template](cp1_notes_template.md). | Attend and prepare your part of the [walkthrough](cp1_talk.md). | Record any changes to the frozen design as dated amendments before G2 and before examining crossing outcomes. |
| Mon 7 Dec evening | Fill `label` in `stance_sheets/dev_reliability/<topic>/harry.csv` (60/topic) and `stance_sheets/dev/<topic>/harry.csv` (up to 40/topic). Save both as `harry.completed.csv` in their original stage directories. Use the confirmed stance codebook. Reserve 400 min total at two minutes per user. | Fill `label` in `stance_sheets/dev_reliability/<topic>/teammate.csv` and save as `teammate.completed.csv`. Reserve 240 min total. | Run `python -m wtad stance-eval --stage dev --topic <topic>` after both returns for each topic. Archive originals before discussion. |
| Tue 8 Dec | Review both fitted proposals, save all approved cutoffs together in `config/stance_thresholds.toml` and record the blinded topic decision after reviewing the receipts. If a required criterion fails, follow the approved branch before running outcome commands. | No new coding is scheduled. | Fit both candidates first. After approval, predict and build both gate receipts against the same thresholds file. |

Use the Friday–Monday allocation in the [audit](../docs/audit_T18.md#workload). If Harry predeclares the one-topic fallback before coding, set `$topics` to that topic and apply the same criteria.

```powershell
$topics = @('israel_palestine', 'russia_ukraine')
foreach ($topic in $topics) {
    python -m wtad stance-fit --topic $topic
    if ($LASTEXITCODE -ne 0) { throw "Stance fitting failed for $topic" }
}
```

Harry approves all applicable numeric tables and sets their status to `frozen` in one save. Both prediction receipts bind to the same file hash.

```powershell
foreach ($topic in $topics) {
    python -m wtad stance-predict --topic $topic
    if ($LASTEXITCODE -ne 0) { throw "Stance prediction failed for $topic" }
    python -m wtad g2-feasibility --topic $topic
    if ($LASTEXITCODE -ne 0) { throw "Feasibility check failed for $topic" }
    $receipt = Join-Path $env:WTAD_CODING_ROOT "derived/stance_keys/model/$topic/g2_feasibility.json"
    python -m wtad gate-g2 --topic $topic --feasibility $receipt
    if ($LASTEXITCODE -ne 0) { throw "Gate evaluation failed for $topic" }
}
```

Use a separate private folder for all work in progress and archived returns. Leave labels and evidence text out of shared reports and Git. If access remains blocked, use the aggregate CP1 brief and carry G2 as pending.
