# Methods

## Stance coding and classifier

For Israel–Palestine, the v0 proposition is “There should be an immediate ceasefire in Gaza.” Side A supports it and side B opposes it, including calls for postponement. For Russia–Ukraine, the proposition is “International military assistance to Ukraine should continue.” Side A supports continuing some assistance and side B wants it to end or pause now. We label accounts within each topic. Approval follows the pilot. [Stance codebook](../../docs/codebook_v0.md) [Propositions and codebook decision](appendix_outline.md#propositions-and-codebook)

We code the account's own stance from reserved evidence. Explicit endorsement or rejection can establish a stance on quoted material. We use mixed for clear positions on both sides without a retraction, neutral for substantive discussion without a position, and insufficient for opaque, tangential or inadequate material. Ambiguous sarcasm, bare headlines, unattributed copies and sympathy alone supply insufficient evidence of a policy position. A clear position is sufficient when the remaining evidence is neutral or unclear.

Nicola and Claudio independently code the cue-enriched post pilot and the random development reliability subset. We exclude pilot authors from both topics before sampling development accounts within terciles of topical posting activity. The issued development sheets show up to 12{{cfg:stance.evidence_cap|0}} reserved posts per account in post-ID order. Nicola codes the development remainder. We train on Nicola's original labels from both development sheets. [Stance workflow decision](appendix_outline.md#stance-workflow)

We fit logistic regression on term frequency–inverse document frequency (TF–IDF) features for words and consecutive word pairs. We use account-grouped cross-validation with outer folds for out-of-fold probabilities and inner folds for sigmoid calibration. Using all reference categories, we choose development-only probability cutoffs maximising each side's F₁ score, the harmonic mean of precision and recall. Ties favour precision and then the stricter cutoff. For the topic gate (G2), we reselect cutoffs inside each outer training fold and evaluate its validation users once. We fit the production model on binary-labelled development users and abstain between the frozen cutoffs.

After cutoff freeze, we stratify the held-out draw by prediction, proximity to the decision boundary and activity tercile, excluding pilot authors and development users across both topics. Common-cohort prediction and held-out validation use identical de-duplicated evidence, up to 12 distinct raw texts in lowest representative post-ID order, and the development model is trained on the evidence as issued on the development sheets. Nicola labels all sampled users. Claudio labels a stratified half that includes every predicted-minority user when they fit within that half. In overflow we allocate the half proportionally across priority strata. Both sides receive priority on a tie. Nicola's classifier estimates use inverse first-phase probabilities. Claudio's estimates and primary held-out agreement use the inverse product of first- and second-phase probabilities and cover strata with positive inclusion probability at both phases.

## Agreement, gate and final validation

We show confusion tables and raw agreement for the full stance categories and for A, B and not-assignable, which pools mixed, neutral and insufficient. For held-out reliability, weighted Cohen's κ is primary and unweighted κ is descriptive. We report κ only if each coder's unweighted count in each category reaches *m* = 10{{res:kappa_validation_synthetic.minimum_category_count_per_coder|0}} under the scheme or reaction variable being evaluated. We use paired ninety-five percent bias-corrected and accelerated (BCa) bootstrap intervals when defined, respecting the sampling strata for weighted agreement. [@cohen1960; @efron1987]

For sparse tables we report the triggering counts and shares, raw agreement and category-specific agreement with Wilson intervals. Specific agreement divides twice the joint assignments to a category by all assignments to it. We transform Wilson bounds for the fraction assigned by both coders among rows assigned by either to the specific-agreement scale. When neither coder uses the category, specific agreement is undefined. The weighted Wilson intervals use Kish effective counts. [@kish1965; @cicchetti1990; @wilson1927]

G2 requires at least sixty double-coded development users, unweighted pre-adjudication collapsed κ of at least six tenths, and out-of-fold minority precision of at least eighty percent with a ninety-five percent Wilson lower bound of at least sixty-five percent. The minority is the smaller predicted binary side in the common cohort. The denominator includes every prediction of that side. G2 also requires at least one hundred predicted minority accounts and a projected interval half-width of at most five percentage points for the pooled pair contrast. We use the median half-width of the ninety-five percent intervals under side permutations preserving the cohort side totals. Both sides must pass the precision rule on a tie. An undefined criterion fails in a completed evaluation.

At least three hundred labelled matched reply–repost targets before follow scoring makes the same-post comparison central. With fewer targets we retain it and emphasise pooled pairs and bridges. We apply the branch rule after both blinded verdicts are complete. Follow-only uses the retained interactions and forms the common cohort without stance or endpoint evidence eligibility. We estimate the equal-post mean reply minus repost gap in size-matched overlap percentile, with the far-share gap and quote contrast secondary, and report pooled far shares and follow coverage.

We report precision among all predictions of a side, recall among all reference labels of that side, and binary assignment coverage. Final validation requires weighted held-out minority precision of at least eighty percent against each coder and at least one hundred predicted minority accounts in the common cohort verified independently by both coders. Any supplementary verification labels stay outside training and held-out precision. We withhold affected substantive claims if final measurement remains unresolved.

## RQ1 · Layer mixing and same-post contrasts

We retain interactions with A or B at both endpoints. We intersect the sets of actors and targets active in each layer and induce each layer on the intersection once, retaining accounts that become inactive. For each layer we count distinct directed actor–author pairs, counting reverse pairs separately. In the mixing table, $N_{ab}$ is the count with actor stance $a$ and target stance $b$, both drawn from A and B. The crossing share is

$$
\frac{N_{AB}+N_{BA}}{N_{AA}+N_{AB}+N_{BA}+N_{BB}}.
$$

We report the cell counts and row percentages and use both the sender-side total and layer total for the directional crossing shares. We substitute retained events for pairs in the event sensitivity. A zero denominator leaves the share undefined.

We compare all-post distinct pairs, all-post actor–post observations, actor–post observations on shared targets and equal-weight within-post contrasts. An actor appears once per post and layer in the last three steps. The headline estimates reply minus repost in percentage points on posts with scorable reactors in both layers. The full labelled ladder gives the coverage comparison and repeats the contrasts on the subset shared by all layers. For scored and full labelled within-post contrasts, we bootstrap target authors as blocks and check sensitivity to omitting each author.

For pooled pairs, we fit a linear probability model with layer indicators and no intercept. Its coefficients are raw crossing shares. The Carlson-corrected Aronow–Samii–Assenova dyadic sandwich sums score outer products by endpoint across both roles and subtracts the unordered-dyad term. We scale the covariance by the observed endpoint count divided by that count minus one and use the denominator as the degrees of freedom for Student's $t$ reference. We adjust the three zero-gap tests within topic and primary unit by Holm's method. With adequate measurement, a marginal ninety-five percent interval must fall strictly inside plus or minus five percentage points to classify the gap as precisely below our smallest effect size of interest. We also give the ninety percent classification. [@holm1979; @aronow2015; @carlson2024]

### Degree-preserving references

For distinct pairs we sample simple directed graphs with the observed in- and out-degrees using symmetric switches and directed triangle reversals. For events we preserve in- and out-strengths using loop-free swaps and rotations on distinguishable stubs, allowing repeated arcs. Rejections count as self-transitions. We hold the cohort and labels fixed. The analytic stub benchmark sums the two products of opposite-side sending and receiving margins under random pairing. [@berger2010]

We check graph validity and fixed margins, and track acceptance, overlap with the starting network, traces, autocorrelation and Monte Carlo error. We require the rank-normalised and folded split-chain diagnostic and the effective sample sizes for the mean and both tail indicators to meet the registered thresholds before publishing a null interval and two-sided tail probability. If the checks fail after the prespecified retries, we flag the reference as uncalibrated and give the observed share and analytic stub benchmark, alongside a null mean where available. Null variation, dyadic uncertainty and label-error uncertainty describe different quantities.

## RQ2 · Follow overlap and decomposition

In the undated follow snapshot, we count common followees after excluding the possible direct follow in each direction. We calibrate within each topic before consulting stance labels. We pool retained distinct directed pairs across layers for calibration, sort the two adjusted list sizes and bin both coordinates on the base-two logarithmic scale. We use the narrowest aligned reference bin with at least one hundred pairs, doubling both coordinate widths for sparse bins. Each parent reference uses all pairs it contains. The score is the fraction of reference counts below the observed count plus half the fraction tied. Far is at or below the reference median and near is above it. The analytic z-score failed to reproduce the expected calibration for hub-involved pairs in bipartite stub-matching simulations. [Follow-overlap validation](../../docs/task_reports/T23.md)

Let $r$ denote replies, $p$ reposts and $s$ an overlap stratum. For layer $\ell$, let $w_{\ell s}$ be the fraction of eligible layer weight in $s$ and $c_{\ell s}$ its crossing share. Bars denote the arithmetic mean of the two layers' values. Kitagawa's symmetric decomposition of the reply minus repost gap $\Delta$ is

$$
\begin{aligned}
C &= \sum_s (w_{rs}-w_{ps})\,\bar c_s,\\
W &= \sum_s \bar w_s\,(c_{rs}-c_{ps}),\\
\Delta &= \sum_s w_{rs}c_{rs}-\sum_s w_{ps}c_{ps}=C+W .
\end{aligned}
$$

Here $C$ is the composition component and $W$ is the difference in crossing rates at comparable follow overlap. We report stratum rates, weights and denominators. A stratum empty in both layers contributes zero. When only one layer has observations in a stratum, the decomposition is undefined and we report the marginal gap where available. [@kitagawa1955]

For the **pooled pair estimand**, each scored directed pair contributes once per layer. We use the analytic delta method with the dyadic covariance for the gap and both components, holding the cohort, scores and cutoffs fixed. For the **same-post estimand**, we use one shared set of targets with scored eligible reactors in both layers. Each unique reactor gets the reciprocal of its layer's reactor count on its post, so every post contributes equal total weight in each layer. We pool these weighted observations before computing the cell rates and weights. Individual posts may have empty cells. The headline sentence uses this same-post gap. We report losses relative to all labelled matched posts and separately count stricter support with at least two scored actors in each layer-by-overlap cell.

For the supporting interpretation of reactions, we sample scored reply and quote events by crossing direction and overlap, keeping same-stance controls. Nicola labels every sampled event and Claudio independently labels a stratified half. We code position, hostility and context sufficiency from masked actor and target text, retaining unclear or missing-context cases. We estimate finite-frame rates and cross-minus-same differences from Nicola's original labels with inverse selection weights and use exact hypergeometric cell intervals with Bonferroni bounds for combined estimates. [Reaction codebook](../../docs/rq2_codebook_v0.md)

## RQ3 · Bridges on held-out links

We hash unordered account pairs into two folds, keeping both directions, repeated events and all layers together. On the training links we rank common-cohort accounts by distinct far, opposite-side partners across both roles and all layers. On the held-out links we count retained far cross-stance pairs once per direction and layer, treating a pair as removed when either endpoint is removed. We divide by all eligible far cross-stance pairs in that evaluation fold before removal.

We compare targeted, high-degree and random removals with the same account budget, matching random removals on stance and binned training in- and out-degree. We report recurrence at a budget only when targeted retention falls strictly below the central ninety-five percent matched envelope in both fold orders. We give all-crossing references and compare degree, k-shell and betweenness as predictors of held-out partners. In the follow-only branch, ranking and retention use far links and matching uses training degrees alone. Hypothetical removal describes the structure of the observed graph.

## Supporting analyses and sensitivity checks

For S1, on a fixed labelled panel we divide crossing replies and quotes by all eligible authored events in their layer and week. Weeks follow the recorded action clock. We use dyadic intervals and compare the fixed panel with all active labelled users. We decompose the pre/post change into persistent senders' rates, activity weights and sender entry or exit. We repeat the event contrast at two wholly pre-event placebos and rerun the series excluding accounts with known omissions. We omit S1 if the minimum-result gate (G3) fails. [Event series decision](appendix_outline.md#event-series)

For S2, we reproduce Conover's Twitter benchmark for the United States midterm elections of two thousand ten. The retweet and combined mention/reply shares use distinct directed pairs with two published labels in each layer's released largest weakly connected component. We report event shares and a temporal hold-out using early retweet-community labels, with a dyadic layer contrast and calibrated null references. For An and colleagues, we divide the sum of the two cross-party cells by all four published partisan cells for each reaction type. We preserve each comparison's topic, period, label source and unit. [@conover2011; @conoverArchive; @an2024]

The sensitivity table varies the unit, cohort, direction, post matching, dual-action handling, dictionary, language, evidence threshold, stance cutoffs and label source. It also covers high-degree accounts, actor weights, label error, dependence, late targets and release coverage. We check overlap using terciles, Adamic–Adar weights, removal of the most-followed percentile and size-matched Jaccard overlap. We report the scope and denominator for each variant. [Sensitivity decisions](appendix_outline.md#sensitivity-table)

## Blinding, freeze and reproducibility

We shuffle independent coding sheets and use separate hashed display identifiers. We hide predictions, sampling strata, network position, paired membership where applicable, and the other coder's labels. We preserve the original returns before comparison and store adjudication separately. We freeze the design and record any amendments before examining crossing outcomes. We record dated blinded gate decisions and bind production predictions to the approved cutoffs, coding inputs and extraction manifest.

We record each exhibit's inputs, code, configuration, seed, unit and denominators. The results manifest inventories aggregates and figures with checksums. Nicola leads the clean-machine rebuild in the locked environment with verified and authorised inputs. We rebuild the fixture and selected branch, compare outputs to the submitted manifest with `rebuild-check`, reconcile field differences and validate citations with `check-report`. [Rebuild protocol](../../docs/REBUILD.md)
