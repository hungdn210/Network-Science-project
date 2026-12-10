# CP1 method examples

## Kitagawa on one post

Count distinct scored reactors per layer. A crossing connects opposite stances. Low and high overlap are the plan’s far and near strata.

| Stratum | Reply crossing rate | Reply composition | Repost crossing rate | Repost composition |
| --- | ---: | ---: | ---: | ---: |
| Low | 6/8 = 0.75 | 8/10 = 0.80 | 1/2 = 0.50 | 2/10 = 0.20 |
| High | 1/2 = 0.50 | 2/10 = 0.20 | 2/8 = 0.25 | 8/10 = 0.80 |

For replies `r` and reposts `p`, `w` is the stratum’s share of layer weight and `c` its crossing rate. Bars average layers. Reply minus repost is `Δ = C + W = 7/10 − 3/10 = 40 pp`.

- Composition `C = Σₛ (w_rs − w_ps)c̄_s = 0.60 × 0.625 − 0.60 × 0.375 = 15 pp`.
- Within-overlap rate `W = Σₛ w̄_s(c_rs − c_ps) = 0.50 × 0.25 + 0.50 × 0.25 = 25 pp`.

The headline wording for `W` is **“difference in crossing rates at comparable follow overlap”**. Homophily and influence remain indistinguishable, and the decomposition makes no causal claim.

**Pool three posts.** Add a low-only post (1/2 replies and 2/4 reposts cross) and a high-only post (3/6 and 1/2 cross). Weight each of the `n` reactors in a post-layer cell by `1/n`. The pooled `(total, crossing)` weights in low then high are `(1.8, 1.1)` and `(1.2, 0.6)` for replies and `(1.2, 0.6)` and `(1.8, 0.7)` for reposts. These give `C ≈ 2.22 pp` and `W ≈ 11.11 pp`, summing to `(40 + 0 + 0)/3 ≈ 13.33 pp`.

**Say it in 30 seconds** “Part of the gap comes from whom replies and reposts reach. Part comes from different crossing rates within the same overlap groups. We give each shared post equal weight in each layer and pool its weighted reactors before splitting the gap.”

**Likely examiner questions**

- **Can an overlap cell be empty?** A post can lack a cell if both layers have scored reactors. A pooled stratum empty in both layers contributes zero. One present in just one layer leaves both components undefined even when the total gap is available.
- **What does matching on a post hold fixed?** It fixes the observed target text and author. The reactors still choose whether and how to react.

## Why observations are dependent

`A→X` and `A→Y` share the responding author A. A’s tendency to reply across stance can make the two outcomes move together. Treating them as independent drops this positive covariance and understates uncertainty.

The dyadic-robust estimator for pooled pairs (Aronow, Samii and Assenova, 2015) sums scores by account across both roles and forms products of those sums. It subtracts unordered-pair products to correct double counting. The Carlson correction scales covariance by `G/(G−1)` and uses a t reference with `G−1` degrees of freedom. `G` counts distinct endpoints.

**Toy variance.** In one layer both A edges cross, and disjoint edges `B→C` and `D→E` stay within stance. The share is 0.5 and the scores are `+0.5, +0.5, −0.5, −0.5`. Under independence, variance is `1/(3 × 4) = 1/12 ≈ 0.0833`. Squared endpoint sums total `1² + 6 × 0.5² = 2.5`. Squared pair sums total `1`. The corrected dyadic variance is `(2.5 − 1)/4² × 7/6 = 7/64 ≈ 0.1094`.

**Say it in 30 seconds** “One person can shape several edges. The variance calculation lets edges that touch the same account move together, even if the account changes roles. It counts each shared pair once and scales uncertainty by the number of accounts.”

**Likely examiner questions**

- **Does deduplicating directed pairs remove dependence?** Distinct pairs can still share an account. A pair can also recur in reverse or across layers and then share both endpoints.
- **What uncertainty goes with the same-post gap?** The same-post gap uses a target-author block bootstrap. Each block keeps all of that author’s matched posts and both layers together.

## Two-phase weights

**Phase 1.** B is the predicted minority in the common cohort. U is one of 2 drawn from a B stratum of 8, so `p1 = 2/8 = 1/4`. Strata combine prediction, whether `P(A)` is in `[0.40, 0.60]`, and activity tercile. Nicola codes all 10 toy draws.

**Phase 2.** All 4 predicted-B draws fit in Claudio’s 5 places, so priority accounts have `p2 = 1` conditional on phase 1. Proportional allocation with random rounding gives each of the 6 others `p2 = 1/6`. U’s paired weight is `1/(p1 × p2) = 4`.

**Weighted κ.** If Nicola calls U B and Claudio calls it insufficient, add 4 to that off-diagonal cell. The weighted diagonal share gives observed agreement `Pₒ`. Chance agreement `Pₑ` sums products of corresponding weighted marginal shares. Then `κ = (Pₒ − Pₑ)/(1 − Pₑ)`.

**Claudio’s minority precision.** U adds 4 to the predicted-B denominator and 0 to the confirmed-B numerator. If Claudio confirms the other three predictions with weights 4, 2 and 2, precision is `(4 + 2 + 2)/(4 + 4 + 2 + 2) = 2/3`. Nicola's precision uses phase-one weights on the full sample.

**Say it in 30 seconds** “We draw accounts within strata. Claudio codes half and takes every predicted-minority account when they fit. The inverse chance of making both draws weights each paired account for agreement and Claudio’s precision.”

**Likely examiner questions**

- **What if priority cases exceed half?** Allocate the rounded-up half proportionally within priority strata, averaging probabilities over rounding. Other strata have zero chance and fall outside the weighted overlap estimates. On a binary tie both sides get priority.
- **Would you report κ from this toy sample?** Each coder needs at least 10 paired assignments per category in unweighted counts. For sparse categories use raw and specific agreement with Wilson intervals.

## Terminology box

> - **Mixing matrix** counts edges by sender and receiver group. **Assortativity** is a summary coefficient derived from that matrix.
> - **Bridging accounts** connect stance groups in RQ3. Removing a **bridge edge** increases the number of connected components. RQ3 uses the account meaning.
> - **Configuration model** pairs stubs at random with fixed degrees. Our pair null rewires simple directed graphs, preserving each account’s in-degree, out-degree and stance.
> - **Common neighbours** measure neighbourhood similarity. We count shared followees after removing each endpoint from the other’s list and compare counts for similar list sizes.

## Lecture map

- **Kitagawa** draws on homophily, influence and shared environments. [L11, slides 20–23](<../../UZH_master_materials/UZH_modules/Network Science/materials/Lecture Slides/L11_Social_Networks_2026-handout.pdf#page=20>)
- **Dyadic inference** uses shared endpoints, as in local clustering. [L02, slides 34–35](<../../UZH_master_materials/UZH_modules/Network Science/materials/Lecture Slides/L02_Statistical_Properties_2026.pdf#page=44>)
- **Two-phase weights** apply stratified sampling to network data collection. [L02, slide 47](<../../UZH_master_materials/UZH_modules/Network Science/materials/Lecture Slides/L02_Statistical_Properties_2026.pdf#page=62>)

## What we can claim today

The pipeline, joins, feasibility checks and Twitter benchmark reproduction exist. The stance results are blinded until G2 on 8 December. The clean-machine rebuild is still ahead.

## Planned annotation counts

Report posts, distinct accounts (including pilot authors) and independent judgements separately. Two coders on one account give one account and two judgements.

| Stage | Planned sample | Judgements per topic at full draw |
| --- | --- | ---: |
| Pilot | 20 reserved posts per topic | 40 |
| Development | Up to 100 accounts per candidate topic, 60 double-coded | 160 |
| Held-out | Up to 200 new accounts per selected topic | 300 |
| Topicality | Up to 100 posts per stratum per topic, four strata | 400 |
| RQ2 meaning coding | Up to 120 crossing and 40 same-stance events | 240 per variable |

Nicola codes all held-out accounts and RQ2 events. Claudio codes half of each sample, rounded up.
