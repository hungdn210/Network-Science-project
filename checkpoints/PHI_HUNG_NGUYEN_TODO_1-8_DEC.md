# Phi Hung Nguyen's checklist · 1–8 December 2026

Shengliang Zhu agreed by email to the formal check-in on **Monday 7 December**. Confirm the time and meeting point with him. Nicola is coder A and codes topicality. Claudio is coder B. Phi Hung Nguyen reviews the hand traces and repost text mismatches. [Coder roster](../config/coders.toml) · [Team guide](../docs/TEAM_GUIDE_NICOLA_CLAUDIO.md)

On the approved machine, set `WTAD_DATA_ROOT` to the archive root and use the existing private writable coding root for `WTAD_CODING_ROOT`. If the old stance sheets are under the archive root and Phi Hung Nguyen can write there, use that same directory for both variables. Send each coder only their own `derived/outbox/<person>/` folder and keep the keys private. Each coder sends the completed CSVs to Phi Hung Nguyen through the same private channel. Phi Hung Nguyen files them in `derived/inbox/<person>/`.

| When | Phi Hung Nguyen | Nicola | Claudio |
|---|---|---|---|
| Before coding starts | Confirm the meeting arrangements. From main, run the commands below and distribute the three outboxes privately. | Read the stance codebook in your outbox. | Read the stance codebook in your outbox. |
| Fri 4 Dec, 20:00 | After both independent returns, run `python -m wtad stance-eval --stage pilot --topic <topic>` for each topic. Review the codebook using the archived pilot. | Fill `label` in both pilot sheets (40 rows total). | Fill `label` in both pilot sheets (40 rows total). |
| Sun 6 Dec, 22:00 | After both reliability returns, run `python -m wtad stance-eval --stage dev --topic <topic>` for each topic. Archive the originals before discussing disagreements. | Fill `label` in both `dev_reliability` sheets (60 per topic) and both `dev` training sheets (up to 40 per topic). | Fill `label` in both `dev_reliability` sheets (60 per topic). |
| By Sun 6 Dec, CP1 preparation | Review one diagnostic per hand-trace sheet and the repost text mismatch against the [data contract](../docs/data_contract.md). Record discrepancies privately and finish the remaining traces by 12 Dec. | Prepare your walkthrough segment. | Prepare your walkthrough segment. |
| Mon 7 Dec, CP1 at the agreed time | Bring the [CP1 brief](cp1_brief.md), available aggregate pilot evidence and the [questions for Shengliang](cp1_decisions_to_ask.md). Record feedback using the [notes template](cp1_notes_template.md). | Attend and present your part of the [walkthrough](cp1_talk.md). | Attend and present your part of the walkthrough. |
| Mon 7 Dec evening | Consider CP1 feedback, set the G2 rule status in `config/project.toml` to `frozen` and enter the dated freeze in [the analysis plan](../analysis_plan.md). | Discuss pilot disagreements once the originals have been archived. | Discuss pilot disagreements once the originals have been archived. |
| Tue 8 Dec | Fit, approve cutoffs, score and finish G2 where development reliability passed. Record the blinded branch emitted by `g2-decision` before running outcome analyses. | | |
| Sat 12 Dec | Archive the topicality returns and have Claude run `topicality-eval --topic <topic>` for each topic. | Complete both topicality audits following [the coding instructions](../docs/dictionaries.md#coding-the-topicality-audit). | |
| Wed 16 Dec | Archive both held-out returns for each selected topic. | Code all sampled users. | Independently code the stratified half. |
| Fri 18 Dec | Archive both RQ2 returns. | Code all sampled events. | Independently code the stratified half. |
| Sun 3 Jan | Collect the rebuild log. | Run the clean-machine rebuild and record discrepancies. | |

```powershell
uv run --locked python -m wtad coding-outboxes --require-initial
if ($LASTEXITCODE -ne 0) { throw 'Outbox build failed' }
```

This refresh uses the issued pilot and development templates and the existing full Pass 2 topicality sheets and traces. [Handoff commands](../docs/task_reports/T25c.md)

After the freeze, run `python -m wtad gate-g2 --topic <topic>` for each topic with completed development returns that fail reliability. That verdict requires no model or feasibility receipt. Set `$reliabilityPassingTopics` to the keys of the candidates that passed development reliability for the fitting and scoring loops below.

```powershell
foreach ($topic in $reliabilityPassingTopics) {
    python -m wtad stance-fit --topic $topic
    if ($LASTEXITCODE -ne 0) { throw "Stance fitting failed for $topic" }
}
```

Phi Hung Nguyen approves all applicable numeric tables and sets their status to `frozen` in one save. Both prediction receipts bind to the same file hash.

```powershell
foreach ($topic in $reliabilityPassingTopics) {
    python -m wtad stance-predict --topic $topic
    if ($LASTEXITCODE -ne 0) { throw "Stance prediction failed for $topic" }
    python -m wtad g2-feasibility --topic $topic
    if ($LASTEXITCODE -ne 0) { throw "Feasibility check failed for $topic" }
    $receipt = Join-Path $env:WTAD_CODING_ROOT "derived/stance_keys/model/$topic/g2_feasibility.json"
    python -m wtad gate-g2 --topic $topic --feasibility $receipt
    if ($LASTEXITCODE -ne 0) { throw "Gate evaluation failed for $topic" }
}
python -m wtad g2-decision --date 2026-12-08
```

Use a separate private folder for all work in progress and archived returns. Leave labels and evidence text out of shared reports and Git. If access remains blocked, use the aggregate CP1 brief and carry G2 as pending.
