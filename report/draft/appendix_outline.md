# Technical appendix plan

Use compact specification and audit tables to support the main text. Put longer computational records in the repository. Keep source text, keys, labels and adjudication private.

| Appendix | Include |
| --- | --- |
| A. Release, joins and attrition | Acquisition and checksum inventory. Candidate, resolved and rejected references by layer, overall and by recorded in-window minute. Duplicate, collision, inherited-field and dual-action rules. Repost hash denominators and the aggregate disposition of hand traces. CSV multiset reconciliation, layer and date coverage, and the fixed-cohort bounds with assumptions. Topic and layer attrition through evidence eligibility and induction, then labelled attrition by endpoint and label status. |
| B. Topic and evidence design | Strict and broad dictionary rules, weighted topicality audit and hand traces. Nicola codes the audit and Phi Hung Nguyen reviews the traces and repost hash discrepancies. Document the evidence split from the lower 64 bits of the DuckDB MD5 digest of `20261130:<post_id>`, modulo 100, with values below 30 reserved, and the union of exact evidence-copy exclusions. Report the prelabelling both-endpoint and actors-only matched counts for reply plus repost and for all layers, with and without the last 14 target publication days. |
| C. Coding, calibration and gates | Codebook and invented examples, stage roster, sampling seeds, activity strata, text caps, fold sizes and omissions. Document the pilot and random development reliability subset. Calibration uses up to five grouped outer and three grouped inner folds with both sides in fitting and evaluation splits. Show the dev-only cutoff grid and embedded tuning for G2. Tabulate the gates with frozen receipts, both coder comparisons, all-label and binary-reference baselines, and separate supplementary verification. |
| D. Agreement and reaction sampling | Show unweighted and weighted agreement and the sparse-category fallback. For BCa use 2,000 paired draws and delete-one acceleration. In the weighted calculation preserve jackknife stratum totals and hold census strata fixed. If a Wilson bound for the intersection-over-union assignment fraction is $q$, map it to $2q/(1+q)$ for specific agreement. Describe two-phase held-out allocation, random rounding and odd-size rules, any zero-probability strata, the reaction allocation by layer, direction and overlap, same-stance controls, text recovery, sampling weights and simultaneous finite-frame intervals. |
| E. RQ1 inference and null diagnostics | Full matching ladder, direction-specific sender denominators, actor and author coverage, target-author bootstrap and leave-one-author-out. Give the endpoint and unordered-dyad sandwich, covariance scale $G/(G-1)$ and $G-1$ reference degrees of freedom for $G$ observed endpoints. Document actor- and target-only resampling and the separate label-error interval. Include pair and event samplers and exact fixture checks. For production, report chain acceptance, traces, Monte Carlo errors and retries. Require split rank-normalised/folded $\hat R \leq 1.01$ and effective sample sizes of at least 1,000 for the share and both quantile indicators. |
| F. RQ2 overlap and decomposition | Follow direction, crosswalk, coverage states and index checks. Show log-bin coarsening, midrank percentile, median ties and overlap variants. Document the failed analytic z-score in hub simulations. Include stratum totals and the analytic delta method for the directed-pair decomposition. Give post weights, scored denominators and losses alongside the stricter four-cell support count. |
| G. RQ3 held-out evaluation | Give the unordered-pair hash, fold orders, budgets, removal rankings and matching cells. Describe adjacent-bin coarsening, draw counts, conditional matched bounds and the claim rule. Detail role denominators and training centrality specifications for held-out partner prediction. |
| H. S1 and S2 specifications | Specify the event series and pre-event windows below. For S2, document the Twitter 2010 Conover release's direction, component denominators, shared user index and 21-day early-retweet hold-out. Show how the An et al. four cells enter each layer share and list the comparability dimensions. |
| I. Sensitivity and rebuild | Give the registered sensitivity grid with scope, numerator, denominator and uncertainty for each variant. Include the freeze and amendment log, the G2 decision record, `rebuild-check` dispositions and the clean-machine recipe and receipt. |

## Open protocol decisions

### Propositions and codebook

[[PENDING DECISION 1]] Phi Hung Nguyen approves the v0 propositions and stance codebook after the independent pilot. Record any wording changes and recode affected rows before fitting.

### Stance workflow

[[PENDING DECISION 2]] Phi Hung Nguyen approves the roster, development-only cutoff procedure and fitted numerical cutoffs. G2 requires collapsed κ ≥ 0.60, out-of-fold minority precision ≥ 0.80 and its lower 95% Wilson bound ≥ 0.65. The other criteria are at least 100 predicted minority accounts and a projected 95% half-width of at most 5 percentage points. Final validation requires weighted held-out minority precision ≥ 0.80 against both coders and at least 100 predicted minority cohort accounts verified by both original coders.

### Event series

[[PENDING DECISION 3]] Phi Hung Nguyen approves S1 after the core exhibits, subject to the G3 cut. The weekly series has 12 weeks on each side of 7 October 2023. Use four weeks on each side for the event and placebo comparisons. The placebo windows are [15 July, 9 September) around 12 August and [12 August, 7 October) around 9 September, all on the 2023 recorded archive clock. The event comparison is [9 September, 4 November).

### Sensitivity table

[[PENDING DECISION 4]] Phi Hung Nguyen approves the label-source, cutoff and language variants. Preserve the original estimates after freeze, record deviations and give the reason for each unavailable comparison.
