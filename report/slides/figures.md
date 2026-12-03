# Exhibit sources

Commands below run via `uv run --locked`. Paths are relative to the checkout root. Use real results for the final exhibit and use the synthetic versions to rehearse the visual explanation. Every final caption states population, unit, denominator, window and interval meaning.

## Main exhibits

| Exhibit | Analysis target and JSON | Figure status |
| --- | --- | --- |
| 1. Eligibility and stance audit | `python -m wtad pass2` → `results/attrition_v0_israel_palestine.json`, `results/attrition_v0_russia_ukraine.json`, `results/deciding_number_v0.json`, `results/pass2_diagnostics_v0.json`. `python -m wtad stance-eval --topic TOPIC --stage heldout` → private `derived/stance_keys/heldout/TOPIC/evaluation.json` for publication as `results/stance_validation_TOPIC_heldout.json`. The approved choice comes from `analysis_plan.md`. | Pass 2 aggregate JSON and companion attrition tables exist. Labelled loss, validation and final composite exhibit pending. |
| 2. Directed mixing matrices and arrow schematic | `python -m wtad rq1 --real` or `python -m wtad all --teammate ALLOCATION` → `results/rq1.json`, `layers` and `mixing_by_cohort`. | Synthetic matrices in `results/rq1_synthetic.json` exist. Real matrices and schematic layout pending. |
| 3. Observed crossing, directed null and contrast | `python -m wtad rq1 --real` or `all` → `results/rq1.json`, `null_references` and `pooled_pair_lpm`. `python -m wtad figures` renders the contrast panel. | Synthetic contrast `figures/rq1_synthetic.png` and standalone synthetic diagnostics exist. Real results and combined observed-versus-reference panel pending. |
| 4. Same-post ladder and coverage | `python -m wtad rq1 --real` or `all` → `results/rq1.json`, `same_post`. `python -m wtad figures` renders the ladder in `figures/rq1.png` and `.pdf`. | Synthetic ladder exists in `figures/rq1_synthetic.png`. Final directional and coverage panel pending. |
| 5. Held-out bridge removal | `python -m wtad rq3 --real` or `all` → `results/rq3.json`. `python -m wtad figures` renders `figures/rq3_removal.png`. | Synthetic removal and concentration figures exist. Real curves pending. |
| 6. Meaning of crossing | `python -m wtad all --teammate ALLOCATION` → `results/rq2.json`, `estimates`, `sampling` and `agreement`. `python -m wtad figures` renders `figures/rq2.png`. | Synthetic RQ2 position figure exists. Real estimates, direction and missing-context panels pending. |

## Supporting exhibits and slide cards

| Exhibit | Target and JSON | Status |
| --- | --- | --- |
| Dictionary validation | `python -m wtad topicality-eval --topic TOPIC` → private `derived/coding_returns/topicality_TOPIC_evaluation.json`, for publication as `results/topicality_TOPIC.json`. | Code and Pass 2 strata exist. Weighted audit values pending frozen returns. |
| Label validation and reliability details | `python -m wtad stance-eval --topic TOPIC --stage STAGE` → private `derived/stance_keys/STAGE/TOPIC/evaluation.json` (`dev` uses `dev_reliability`). `python -m wtad kappa-validation` → `results/kappa_validation_synthetic.json`. | Synthetic calibration exists. Real validation and appendix tables pending. |
| Sensitivity table | `python -m wtad core --topic TOPIC` or `all` → `results/sensitivity_TOPIC.json`. | Producer exists, real table pending. |
| Degree distributions | `python -m wtad rq1 --real` → `results/rq1.json` and null graph summaries. Full per-layer distribution rendering and an aggregate distribution producer are pending if the appendix needs them. | Pending. |
| Null diagnostics | `python -m wtad rq1 --real` → `results/rq1.json` under `null_references`. `python -m wtad null-diagnostics --synthetic` → `results/null_diagnostics_synthetic.json` and `figures/null_diagnostics_synthetic.png` / `.pdf`. | Synthetic diagnostics exist. Real null diagnostics pending. |
| Weekly series (S1 if included) | `python -m wtad supporting --s1 --topic TOPIC` → `results/s1.json`. | `results/s1_synthetic.json` exists. Real data and chart pending. |
| Historical benchmark (S2) | `python -m wtad supporting --s2` → `results/s2_twitter2010.json` and `figures/s2_twitter2010.png`. | JSON and figure exist. |
| API timing audit | `python scripts/api_timing_audit.py REQUESTS RECORDS` → `results/api_timing_audit.json` from the private `api-samples/` bundle. | Producer exists. Frozen sample and final exhibit pending. |
| Archive coverage and clocks | `python -m wtad.release_gap --data-root DATA_ROOT` → `results/release_gap.json`. `python scripts/plot_release_gap.py results/release_gap.json figures/release_gap_monthly.png` → monthly figure. `python scripts/report_data_provenance.py RECEIPT` → `results/report_data_provenance.json`. | Aggregate JSON and monthly figure exist. |
| Rebuild check card | `python -m wtad rebuild-check --manifest REFERENCE` and `python -m wtad check-report REPORT` → stdout logs. Machine-readable reference is `results/MANIFEST.json`. | T20 fixture log exists after verification. Claudio's independent clean-machine run log is pending. |
