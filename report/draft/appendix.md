# Technical appendix

<!-- res-round: 2 -->

## A. Release, joins and attrition

| Check | Specification and audit record |
| --- | --- |
| Acquisition | Record retrieval date, bytes, publisher MD5 and local `sha256` digest for each file. Retain the verified manifest. [Rebuild guide](../../docs/REBUILD.md) |
| Reference joins | Orient reactor → target author. Tabulate candidate, resolved and rejected references by layer, overall and by in-window clock. Distinguish invalid or absent IDs, author disagreements, collisions and repost-only targets. [Data contract](../../docs/data_contract.md) |
| Cleanup and traces | Keep first exact duplicates and discard conflicting IDs and self-edges. Ignore inherited repost fields. Count and flag both eligible legs of authored dual actions. Compare repost and original hashes where both exist and record aggregate trace dispositions. [Join diagnostics](../../results/pass2_diagnostics_v0.json) |
| Release reconciliation | Match interaction rows as multisets. Report missing occurrences by layer and recorded date. For observed crossings $C$, eligible units $M$ and defensible extra-unit ceiling $B$, report fixed-cohort bounds $C/(M+B)$ and $(C+B)/(M+B)$. State assumptions by unit. [Coverage audit](../../docs/release_gap.md) |
| Attrition | Give events, actors and authors by topic and layer through joins, clock and language filters, topical match, evidence exclusions, endpoint eligibility and induction. Give directed pairs after induction and labelled losses by endpoint and status. |

## B. Topic frame and reserved evidence

| Step | Rule |
| --- | --- |
| Topic anchor | Match strict words and phrases in nonblank authored `eng` targets. A target can match both topics. Use the broad tier for audit and sensitivity. [Dictionary rules](../../docs/dictionaries.md) |
| Topicality audit | Sample strict, broad-only, near-miss and English remainder strata with registered seeds. Weight precision among hits and recall among topical posts by inverse inclusion probability. Nicola codes topicality. Phi Hung Nguyen checks traces and repost hash discrepancies. [Audit settings](../../config/pass2.toml) |
| Evidence split | Hash 20261130{{cfg:project.seeds.label_split}} and the post ID, joined by a colon, using the lower half of DuckDB’s MD5 number. Take the remainder modulo the percentage scale and reserve values below 30{{cfg:pass2.evidence_percent}}. Exclude reserved IDs and exact authored-text copies from sources and targets across both topics, using `sha1` after Unicode and newline normalisation. |
| Evidence and matching | The primary evidence floor is 3{{cfg:pass2.primary_threshold}} distinct reserved posts per endpoint. Tabulate the prelabelling both-endpoint and actors-only counts for reply plus repost and all layers, with and without the final 14{{cfg:pass2.late_target_days}} target publication days. Keep the proxy separate from the later labelled matched count. [Prelabelling counts](../../results/deciding_number_v0.json) |

## C. Stance codebook, sampling and calibration

We code the account’s own view, including explicit endorsement or rejection of quotes. Retractions supersede earlier views. A clear pole takes precedence over neutral or ambiguous material. Sympathy alone leaves stance insufficient. [Stance codebook](../../docs/codebook_v0.md)

| Code | Immediate Gaza ceasefire | Continued international military assistance to Ukraine |
| --- | --- | --- |
| A | “An immediate Gaza ceasefire should come first. The negotiations can continue during it.” | “Keep sending military equipment to Ukraine, even if the next package is smaller.” |
| B | “I oppose a Gaza ceasefire right now. Wait until an enforceable deal is in place.” | “End international military shipments to Ukraine. Keep sending medical supplies.” |
| Mixed, both poles without retraction | “Put a Gaza ceasefire into effect immediately.” / “Do not put a Gaza ceasefire into effect yet.” | “Keep supplying Ukraine with military equipment.” / “All foreign military equipment deliveries to Ukraine should end.” |
| Neutral, substantive discussion with no position | “Which agencies would be responsible for monitoring an immediate Gaza ceasefire?” | “Which governments are voting this week on continuing military assistance to Ukraine?” |
| Insufficient, tangential or unclear evidence | “Gaza again. Well, that's just brilliant.” | “They said ‘stop sending arms to Ukraine’” with no personal reaction or context. |

All examples in the appendix are synthetic. [[PENDING: Phi Hung Nguyen’s post-pilot approval of the propositions and stance codebook]]

| Stage | Unit and strata per topic | Allocation and coding |
| --- | --- | --- |
| Pilot | Reserved posts in opposition, support and other cue strata. Opposition takes precedence. | Draw up to 20{{cfg:stance.pilot_size}}. Allocate twice as many slots per cue as for other posts and redistribute unused slots. Both coders work independently. |
| Development | Up to 100{{cfg:stance.development_size}} accounts by topical activity tercile with seeded ties. | Exclude pilot authors from both topics. Allocate by seeded rotation. Randomly draw 60{{cfg:project.thresholds.minimum_development_reliability_users}} development accounts for both coders. Nicola codes the remainder. |
| Held-out phase one | Up to 200{{cfg:stance.heldout_size}} accounts by predicted A/B/insufficient, inside or outside inclusive midpoint ±0.10{{cfg:stance.unclear_half_width}}, and activity tercile. | Exclude pilot authors and development users from both topics. Use seeded rotation. Nicola codes every row. |
| Held-out phase two | Prioritise predicted minority strata, or both sides on a common-cohort tie. | Claudio codes half, rounded up. Fill spare slots proportionally from other strata. If priority rows exceed the quota, allocate proportionally within priority strata and give others zero probability. |

Draw without replacement within strata using seed 20261206{{cfg:stance.seed|0}} with topic and stage substreams. Apply the per-account cap of 12{{cfg:stance.evidence_cap|0}} in post-ID order. The issued development sheets cap reserved post IDs. Held-out and supplementary verification sheets apply the cap after merging identical raw texts within an account, keeping the lowest post ID. Report capped users and omissions. Shuffle blind copies separately, use different display IDs and mask predictions, strata, paired membership and network positions. Archive originals before discussion and store adjudication separately.

| Model stage | Procedure |
| --- | --- |
| Fit and calibrate | Fit unigram/bigram TF–IDF logistic regression on Nicola’s original binary development labels. Use up to 5{{cfg:stance.outer_folds}} outer and 3{{cfg:stance.calibration_folds}} inner sigmoid-calibration folds grouped by account. Maximise viable fold counts with both sides in every split. Collect more labels if infeasible. Record folds, exclusions and model bindings. |
| Choose cutoffs | Compare development out-of-fold probabilities with all reference categories. Maximise each side’s F-score with equal precision and recall weights on a whole-percentage-point grid, B ceilings below the midpoint and A floors above. Break ties by precision then stricter cutoff. Abstain between cutoffs. |
| Interim precision and final fit | Retune inside each outer training fold using its own grouped out-of-fold predictions. Pool outer evaluation predictions. Infeasible nesting leaves interim precision undefined. Refit on binary development labels and freeze cutoffs before held-out sampling. |
| Evaluate | Report side-specific precision and recall with raw and weighted numerators and denominators, binary assignment coverage and majority baselines for all and binary reference labels. |

[[PENDING: Phi Hung Nguyen’s approval of the roster, cutoff procedure and fitted cutoffs]]

| G2 item | Blinded criterion or reporting rule |
| --- | --- |
| Development reliability | At least 60{{cfg:project.thresholds.minimum_development_reliability_users}} paired accounts. Require original unweighted κ ≥ 0.60{{cfg:project.thresholds.minimum_development_reliability_kappa}} on A, B and not assignable, with 10{{res:kappa_validation_synthetic.minimum_category_count_per_coder}} or more assignments per coder-category. |
| Minority precision | Grouped out-of-fold precision ≥ 0.80{{cfg:project.thresholds.minimum_development_minority_precision}} and Wilson lower bound ≥ 0.65{{cfg:project.thresholds.minimum_development_minority_precision_wilson_lower}} against Nicola, over all predictions of that side. On a tie require both sides to qualify. |
| Minority pool | Require at least 100{{cfg:project.thresholds.minimum_predicted_minority_accounts}} predicted minority accounts in the fixed common cohort. Report the count independently verified in development as descriptive. |
| Attainable precision | Permute assignments with pair sets and side totals fixed. Require median dyadic half-width ≤ 5{{cfg:project.thresholds.maximum_primary_interval_half_width_percentage_points}} percentage points. Count undefined widths as infinite. Archive blinded inputs, defined counts and receipt. [Projection implementation](../../src/wtad/g2_feasibility.py#L18) |
| Same-post emphasis | Centre same-post results with at least 300{{cfg:project.thresholds.minimum_matched_target_posts_for_central_comparison}} labelled reply–repost matched posts before follow scoring. Below this threshold, emphasise pooled pairs and bridges. |
| Branch | Pending if inputs are missing. Undefined completed criteria fail. With both topics passing, Israel–Palestine is primary and Russia–Ukraine replicates. A single pass selects that topic. No passes select follow-only Israel–Palestine. |
| Later validation | Require weighted held-out minority precision ≥ 0.80{{cfg:project.validation.minimum_held_out_minority_precision}} against each coder and at least 100{{cfg:project.validation.minimum_verified_minority_accounts}} predicted minority cohort accounts confirmed by both originals. Supplement verification in seeded order outside fitting and held-out precision. Withhold affected claims if validation fails. |

## D. Agreement and reaction sampling

| Item | Specification |
| --- | --- |
| Reaction frame | Scored binary-endpoint reply and quote events in the primary stance topic. Cross layer, direction and far/near overlap. Same-side controls pool A→A and B→B within layer before splitting by overlap. |
| Reaction allocation | Start with equal far/near quotas within parent cells and larger quotas for crossings. Census short strata and reallocate within parent cells, then across control cells. Record population, draw and probability by stratum. [Sampling implementation](../../src/wtad/rq2.py#L142) |
| Reaction reliability half | Nicola codes all events. Claudio independently codes half, rounded up overall, with stratum quotas rounded up or down. Both reliability halves use seeded systematic random rounding and uniform draws within strata. Store rounding-averaged inclusion probabilities and flag zeros. |
| Reaction categories | Against the immediate target, code support (“Yes, that would help people who work weekdays”), rebuttal (“It doesn’t. The posted hours say Monday to Friday”), information-seeking (“Could you share the new schedule?”), other (“The city also publishes a map of local clinics”) or unclear (“Exactly that”, with target missing). Code hostility as yes/no/unclear and sufficient context as yes/no. Give actor and target text recovery separately. [Reaction codebook](../../docs/rq2_codebook_v0.md) |
| Agreement denominator | Give confusion matrices, paired counts and raw agreement. Stance uses all labels and the A/B/not-assignable collapse. Held-out primary agreement weights by inverse joint inclusion probability, with an unweighted comparison. Reaction agreement is unweighted. |
| Interval and sparse rule | Report κ if each unweighted coder-category count reaches 10{{res:kappa_validation_synthetic.minimum_category_count_per_coder}}. Use 2,000{{cfg:stance.bootstrap_draws}} paired BCa draws, delete-one acceleration, fixed census strata and preserved weighted jackknife stratum totals. Keep eligible κ if BCa is undefined. For sparse cells report raw and specific agreement, Wilson intervals and triggering counts and shares. For specific agreement, take Wilson bounds on the intersection-over-union assignment fraction. Double each bound and divide by that bound plus one. Use Kish effective counts for weighted bounds. An absent category yields undefined specific agreement. [@cohen1960; @efron1987; @cicchetti1990; @wilson1927; @kish1965] |
| Reaction estimates | Weight Nicola’s original indicators by $N_h/n_h$ over eligible cell totals, including unclear and missing context. Give cross-side, same-side and differences overall and by overlap, combining exact hypergeometric cell intervals with Bonferroni bounds. |

## E. Layer inference and null diagnostics

| Item | Specification |
| --- | --- |
| Matching ladder | All-post directed pairs, all-post actor-once counts, shared-post actor-once counts, then equal-weight within-post differences. Repeat on all-layer shared posts. Give target and actor coverage, sender-side denominators, author-block bootstrap and leave-one-author-out. |
| Pooled inference | Subtract unordered-dyad score outer products from endpoint score outer products. Scale covariance by endpoint count divided by that count minus one. Use the reduced count as t degrees of freedom. Give actor-only and target-only bootstraps and separate label-error intervals. [@aronow2015; @carlson2024] |
| Pair and event references | Preserve directed degrees in simple loop-free graphs via edge switches and triangle reversals. Preserve event strengths with loop-free distinguishable-stub swaps and rotations, allowing repeated arcs. Run exact fixture and fixed-margin checks. Compare each unit to its simulated and analytic stub references. |
| Chain schedule | Both units use 4{{cfg:nulls.pair.chains}} independent chains per layer, 12{{cfg:nulls.pair.warmup_sweeps}} warmup sweeps, a sweep between draws, 512{{cfg:nulls.pair.samples_per_chain}} initial draws per chain and 0.10{{cfg:nulls.pair.triangle_probability}} triangle or rotation probability. Double draws until calibration or the retry cap. [Schedules](../../config/nulls.toml) · [Retry cap](../../src/wtad/null_reporting.py#L15) |
| Publication threshold | Require defined rank-normalised and folded split $\hat R$ ≤ 1.01{{cfg:nulls.diagnostics.max_rhat}} and ESS ≥ 1,000{{cfg:nulls.diagnostics.min_ess}} for the share and both quantile indicators. Only calibrated chains support a central interval of mass 0.95{{cfg:nulls.diagnostics.interval_mass}} and an empirical two-sided tail. Give observed share, null mean, gap, analytic reference and calibration status. Retain acceptance, start overlap, traces, autocorrelation and Monte Carlo errors. |

## F. Follow overlap and decomposition

| Step | Rule |
| --- | --- |
| Lists | Index follower → followee in the shared archive ID space. Drop duplicate and self-follows and include noncohort followees. Remove each counterpart from the other’s list. Count missing lists by endpoint and lists emptied by exclusion. |
| Size matching | Pool directed pairs once across layers by topic before labels. Bin list lengths by floored base-two logarithms and sort the coordinates. Double widths in aligned blocks to the narrowest qualifying reference, including finer-bin observations. Scores remain undefined if the whole topic misses minimum support. [Minimum support](../../src/wtad/proximity.py#L19) |
| Scores and variants | The midrank percentile is the count below the pair’s common-followee count plus half the ties, divided by the reference count. Values at or below the reference median are far. Check terciles with ties in the lower stratum, Adamic–Adar with reciprocal log followee degree weights, list-size-matched Jaccard, and trimming the most-followed accounts at the registered percentile with ID tie-breaking. Recompute the bins after trimming. [Overlap specification](../../docs/task_reports/T23.md#amendments-applied) |
| Z-score check | For common count $O$, use $(O-\mu)/\sqrt{\mu}$, with proposed Poisson mean $\mu$ equal to $(k_i/M)(k_j/M)$ times the sum of followee degrees multiplied by their predecessors. The $k$ terms are focal list degrees and $M$ counts right stubs. Sample without replacement in a fixed-degree bipartite configuration and count distinct shared followees. Both hub scenarios fail the moment tolerance. [Simulation design and output](../../docs/task_reports/T23.md#amendments-applied) |

For reply ($r$) and repost ($p$), $w_{\ell s}$ is stratum $s$’s share of eligible layer weight and $c_{\ell s}$ is its weighted crossing rate. Bars average over layers. The gap $\Delta$ is the sum of the following components. [@kitagawa1955]

$$
\Delta_{\mathrm{composition}}=\sum_s (w_{rs}-w_{ps})\bar c_s,
\qquad
\Delta_{\mathrm{within}}=\sum_s \bar w_s(c_{rs}-c_{ps}).
$$

| Estimand or edge case | Rule |
| --- | --- |
| Pooled pairs | Count each scored distinct directed pair once per layer. For row outcome $y$, the rate derivative is $(y-c_{\ell s})/N_{\ell s}$ and the weight-vector derivative is $(e_s-w_\ell)/N_\ell$, where $e_s$ is the indicator vector for the row’s stratum. Apply the dyadic delta method with the same endpoint correction as the pooled contrast. Hold scores, cohort and cutoffs fixed. |
| Equal-weight posts | Retain posts with a scored actor in each compared layer. Weight actor rows by reciprocal distinct reactor counts within post and layer, then pool by stratum. Give the labelled matched denominator, scoring losses, weights and rates. Count posts and authors with at least two scored actors per reply/repost × far/near cell separately. |
| Empty cells | If a stratum is empty in both pooled layers it contributes zero. If only one layer has weight there, both components are undefined. Report the marginal gap if both layer totals are positive. Within-post empty cells are allowed before pooling. |

## G. Held-out bridge evaluation

| Item | Rule |
| --- | --- |
| Folds and ranking | Hash the sorted unordered account pair with seeded BLAKE2b (seed 20261212{{res:rq3_synthetic.seed}}). Assign folds by the digest’s low bit. Keep directions, repeated events and layers of a dyad together. Reverse training and evaluation roles in the second order. Rank the fixed cohort, including isolates, by distinct low-overlap opposite-side training partners across layers and roles, breaking ties by seeded account hash. The follow-only rank uses all low-overlap training partners. |
| Removal and denominator | At 1{{res:rq3_synthetic.planted.fold_orders.0.removal_curve.0.removed_percent}}%, 2{{res:rq3_synthetic.planted.fold_orders.0.removal_curve.1.removed_percent}}%, 5{{res:rq3_synthetic.planted.fold_orders.0.removal_curve.2.removed_percent}}% and 10{{res:rq3_synthetic.planted.fold_orders.0.removal_curve.3.removed_percent}}%, round cohort quotas up and remove accounts simultaneously. Compare the partner rank, highest total training degree and matched removals. The primary denominator counts held-out far crossing pairs once per directed pair and layer. An edge is lost if either endpoint is removed. Give all crossings as a reference. Follow-only uses held-out low-overlap pairs. |
| Matched reference | Match side and binned training in- and out-degree, with a degree-only pool for follow-only. Use a separate zero bin and successive powers-of-two degree bands. Merge adjacent cells within side until each target cell has at least twice its quota or the side is pooled. Include targeted accounts in the candidate pools. Draw quotas without replacement for 500{{res:rq3_synthetic.null.draws_per_comparison}} repetitions. Give coarsening diagnostics and the unshifted central envelope with mass 0.95{{res:rq3_synthetic.null.nominal_coverage}}. |
| Claim and role checks | Count support at a budget only if targeted retention falls strictly below the matched lower bound in both fold orders. Show upper misses and undefined cases. Compute concentration among accounts with a crossing in the relevant sender or recipient role. Count pooled links once per layer and give repeated pairs and accounts common to the top sets across layers. |
| Partner prediction | Compare training degree, k-shell and betweenness against distinct held-out opposite-side partners. Use the simple undirected training union for k-shell and betweenness. Above the exact-graph limit use 128{{res:rq3_synthetic.betweenness_approximation.sampled_sources}} seeded betweenness sources. Report midrank Spearman and top-set precision (intersection divided by predicted set size), with rounded-up quotas, seeded ties and paired-account bootstrap intervals. [Prediction settings](../../docs/task_reports/T8.md) |

## H. Supporting time series and benchmark

| Analysis | Window and denominator |
| --- | --- |
| Weekly event series | Use 12{{cfg:project.s1.weeks_each_side}} weeks on each side of the configured October boundary, with half-open Saturday-midnight bins on the recorded archive clock. Count crossing authored reply and quote events over eligible events by layer and week. Report active senders and recipients for the fixed panel and all active labelled users, with dyadic intervals and coverage exclusions. |
| Event comparison | Use 4{{cfg:project.s1.comparison_weeks_each_side}} weeks before and after the same October boundary, including the lower endpoint and excluding the upper endpoint. |
| Placebo comparisons | Use the same width around the August and September boundaries. The August window ends at the September placebo boundary. The September window ends at the October event boundary, which is excluded. [Calendar boundaries](../../config/project.toml) |
| Sender composition | Compare persistent senders’ pre/post shares. Split their change into the shift in event weights at average crossing rates and the shift in crossing rates at average event weights. Add the change in the full-minus-persistent gaps to the event-weight component for entry and exit. |
| Historical benchmark | Reverse Conover retweets to actor → author and retain mention/reply direction. Align components on the shared user index. Give separate pair and event shares among published-labelled endpoints in each released largest weak component, plus the early-retweet community hold-out. For An et al., divide the sum of both cross-party cells by the sum of all partisan cells for each published layer. Compare periods, topics, platforms, layers and label sources explicitly. [@conover2011; @conoverArchive; @an2024] · [Benchmark and hold-out cutoff](../../docs/benchmark_s2.md) |

[[PENDING: Phi Hung Nguyen’s approval of the event-series protocol, subject to the minimum viable result gate]]

## I. Sensitivity and reproducibility

Change one design choice at a time unless specified. Record scope, unit, crossing numerator, eligible denominator, estimate and interval for every row. Use the corresponding dyadic interval for pooled contrasts and the matching post or null procedure where applicable. Record unavailable or undefined rows with their reasons and identify population or denominator changes when signs differ.

| Variant | Comparison and denominator |
| --- | --- |
| Unit | Distinct directed pairs versus retained events with a null for each. |
| Cohort | Common intersection, union and layer-specific sets, with account and edge attrition. |
| Direction | A→B and B→A over the respective sender-side units and over all eligible units. |
| Same post | All ladder steps, pairwise and all-layer matching, and leave-one-target-author-out. |
| Dual action | Exclude both legs of eligible authored reply-and-quote sources. |
| Dictionary | Strict versus broad at fixed target `eng`. Rebuild the evidence split and cohort. |
| Language | Target `eng` versus source and target `eng` for replies and quotes. Keep target-only eligibility for reposts. |
| Evidence floor | Compare 3{{cfg:pass2.primary_threshold}} with 1{{cfg:pass2.evidence_thresholds.0}} and 5{{cfg:pass2.evidence_thresholds.2}} distinct reserved posts, keeping the split, model and cutoffs fixed. Recompute endpoint eligibility and cohort induction. |
| Label cutoff | Shift each frozen probability cutoff toward and away from the midpoint by the registered perturbation. Clip to the side’s admissible grid. [Perturbation and clipping](../../src/wtad/sensitivity.py#L354) |
| Label source | Compare concordant independent human labels and production labels on the same binary-eligible accounts. Report scope lost. |
| Busiest accounts | Remove the registered number of highest total pair-degree accounts from all layers of the fixed cohort, breaking ties by ascending analysis ID. [Removal quota](../../src/wtad/sensitivity.py#L330) |
| Actor weighting | Compare pooled crossing pairs with the equal-weight mean of actor crossing shares. Use active senders as the denominator and an actor bootstrap for the mean. |
| Label error | Use held-out Nicola binary references to estimate side-specific error via Beta draws with unit pseudocounts for wrong and correct labels. Reassign each account once per draw across all layers and roles. Fix eligibility and report label-only percentile intervals. |
| Dependence | Compare the dyadic interval with actor-only and target-only bootstrap intervals on the same eligible units. |
| Late targets | Exclude the final 14{{cfg:pass2.late_target_days}} target publication days. Recompute the labelled cohort, contrast and matched counts. |
| Release coverage | Exclude known omission accounts as both actors and targets, keeping the original cohort for comparison. Report defensible fixed-cohort coverage bounds by layer and unit. |

[[PENDING: Phi Hung Nguyen’s approval of the label-source, cutoff and language sensitivities]]

| Reproducibility checklist | Record |
| --- | --- |
| Freeze and decision | Frozen plan revision and date, approved configuration, dated amendments, outcome access and blinded topic receipt. Retain original estimable specifications after changes and mark post-unblinding changes exploratory. |
| Exhibit provenance | Release, code revision, input checksums, configurations, seeds, units, numerators and denominators. Preserve initial and final coding receipts privately. |
| Independent rebuild | Use a fresh checkout, locked dependencies and the documented fixture or authorised rebuild inputs. Preserve the submitted hashes as baseline. Record revision, environment, `rebuild-check` dispositions and explanations, field-level comparisons for changed JSON, and `check-report` output. [Clean-machine recipe](../../docs/REBUILD.md) |
| Public artifacts | Check that reports, figures, aggregates and fixtures exclude source text, identifiers and individual labels. Store private keys, receipts and returns separately. |

[[RESULT-DEPENDENT: Add aggregate audit dispositions, the dated topic decision and the clean-machine receipt once available.]]
