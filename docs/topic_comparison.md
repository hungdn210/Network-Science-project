# Israel–Palestine and Russia–Ukraine side by side

*For Nicola: the numbers for the comparison. Please read the last part, "Before you write", first.*

Israel–Palestine is our main topic and Russia–Ukraine is the second one. A script takes all numbers from the files in `results/`, so please do not edit this page by hand.

## Table 1. The two samples

We keep the accounts that take part in all three reaction networks of a topic. The posts are those with at least one reply and one repost that we can score.

| Measure | Israel–Palestine | Russia–Ukraine | In both |
| --- | --- | --- | --- |
| Accounts | 7,222 | 2,557 | 1,157 |
| Posts | 11,984 | 4,793 | 102 |
| Post authors | 2,519 | 817 | 274 |

## Table 2. RQ1 on the same post

The **gap** is the main number. For example, reply − repost asks if the people who reply are closer to the author than the people who repost the same post. Closeness goes from 0 to 100. A negative gap means that the first group is further away.

The **95% interval** shows how much the gap could change with other authors. The **random networks** keep the number of follows and followers of each account and shuffle the rest. If the gap is inside their range, the numbers of follows alone can produce it. **p** is the share of random networks that are at least as far from their average as the real gap. "No direct follow" keeps only people who do not follow the author and whom the author does not follow. Only the first row was planned with random networks. The others are exploratory.

### Israel–Palestine

| Comparison | Posts | Gap | 95% interval | 95% of random networks | p |
| --- | --- | --- | --- | --- | --- |
| Reply − repost (primary test) | 11,984 | −0.82 | −1.60 to −0.07 | −1.80 to −0.23 | 0.68 |
| Quote − repost | 7,013 | −1.80 | −2.43 to −1.14 | −1.06 to 0.39 | < 0.01 |
| Reply − quote | 4,850 | 2.15 | 1.36 to 2.88 | −1.24 to 0.36 | < 0.01 |
| Reply − repost, no direct follow | 3,687 | −2.35 | −3.18 to −1.57 | −1.52 to 0.34 | < 0.01 |

### Russia–Ukraine

| Comparison | Posts | Gap | 95% interval | 95% of random networks | p |
| --- | --- | --- | --- | --- | --- |
| Reply − repost | 4,793 | −1.94 | −4.99 to 0.66 | −1.61 to 1.11 | 0.03 |
| Quote − repost | 2,568 | −2.39 | −4.00 to −0.46 | −1.81 to 0.51 | < 0.01 |
| Reply − quote | 1,480 | 1.29 | 0.04 to 2.76 | −1.26 to 1.88 | 0.21 |
| Reply − repost, no direct follow | 744 | −1.41 | −2.88 to 0.20 | −2.16 to 1.09 | 0.42 |

To be compared with the random networks, the gap is computed in a slightly different way (pairs are ranked within the sample only). This changes it by at most 0.39 points.

### The same with all accounts

The two tables above keep only accounts that take part in all three reaction networks. This table keeps every account. Please look at both before you write about quotes. Many reposts come from less active accounts, and these are further from the author in any case.

| Topic | Comparison | Posts | Gap | 95% interval | 95% of random networks | p |
| --- | --- | --- | --- | --- | --- | --- |
| Israel–Palestine | Reply − repost | 20,208 | −0.37 | −1.04 to 0.22 | −1.13 to 0.01 | 0.54 |
| Israel–Palestine | Quote − repost | 8,798 | −0.41 | −1.05 to 0.27 | −0.54 to 0.75 | 0.12 |
| Israel–Palestine | Reply − quote | 6,614 | 1.65 | 0.91 to 2.36 | −1.37 to 0.23 | < 0.01 |
| Russia–Ukraine | Reply − repost | 9,558 | −0.71 | −1.85 to 0.36 | −0.98 to 0.40 | 0.31 |
| Russia–Ukraine | Quote − repost | 3,972 | −1.22 | −2.53 to 0.34 | −0.89 to 0.74 | < 0.01 |
| Russia–Ukraine | Reply − quote | 2,602 | 1.58 | 0.29 to 2.69 | −1.29 to 0.82 | < 0.01 |

## Table 3. RQ1 checks (reply − repost, unless the row says quote)

| Check | Israel–Palestine posts | Israel–Palestine gap | Israel–Palestine 95% interval | Russia–Ukraine posts | Russia–Ukraine gap | Russia–Ukraine 95% interval |
| --- | --- | --- | --- | --- | --- | --- |
| All accounts, also those missing from one of the three networks | 20,208 | −0.37 | −1.04 to 0.22 | 9,558 | −0.71 | −1.85 to 0.36 |
| Posts closest in time to the follow data | 3,711 | −1.75 | −2.87 to −0.64 | 1,523 | −0.44 | −1.52 to 0.86 |
| People who only replied or only reposted | 9,639 | −1.56 | −2.50 to −0.70 | 3,099 | −2.68 | −5.70 to 0.29 |
| Post fixed effect, reply − repost | 11,984 | −0.05 | −0.66 to 0.54 | 4,793 | −1.59 | −4.38 to 0.88 |
| Post fixed effect, quote − repost | 7,013 | −1.44 | −2.01 to −0.97 | 2,568 | −2.09 | −3.38 to −0.52 |

Each row changes one thing in the reply − repost comparison. The post fixed effect is also a same-post comparison, but posts with many reactions count more.

The next table leaves out one author at a time. It shows the biggest change in the gap, and how many posts that author has.

| Comparison | Israel–Palestine change | Israel–Palestine posts left out | Russia–Ukraine change | Russia–Ukraine posts left out |
| --- | --- | --- | --- | --- |
| Reply − repost | 0.21 | 176 | 1.78 | 629 |
| Quote − repost | 0.12 | 31 | 0.80 | 322 |
| Reply − quote | 0.13 | 57 | 0.27 | 195 |
| Reply − repost, no direct follow | 0.13 | 49 | 0.27 | 35 |

## Table 4. RQ2

A **distant link** is a reaction between two people whose closeness is 50 or less. The other links are **close**. We find the **bridging accounts** (the accounts with the most distant partners) on one half of the pairs, and we test on the other half. Then we swap the halves and take the mean.

The table shows how many links we lose when we remove 1% of the accounts. Two values in brackets are the two halves, when they differ by a percentage point or more.

| Accounts removed and links counted | Israel–Palestine | Russia–Ukraine |
| --- | --- | --- |
| Bridging accounts, distant | 41% | 38% |
| Bridging accounts, close | 29% | 16% |
| Most connected accounts, distant | 38% | 35% |
| Most connected accounts, close | 36% | 25% (24% / 26%) |
| Random accounts, distant | 2% | 2% |

We wanted to compare with random accounts that have as many links as the bridging accounts. This was not possible, because too few other accounts have that many. So the random accounts are from the whole sample.

The next table shows how many of the distant links belong to the top accounts. **Gini** goes from 0 (all accounts have the same number) to 1 (one account has all). **Persistence** compares the two halves: do the accounts with a high share of distant partners in one half also have it in the other? 1 means the same order, 0 means no relation.

One account has one follow list, and this list is used in all its pairs. So persistence tells us about the position of an account. It does not show that the account tries to reach distant people.

| Measure | Israel–Palestine | Russia–Ukraine |
| --- | --- | --- |
| Senders, Top 1% | 15% | 13% |
| Senders, Top 10% | 53% | 51% |
| Senders, Gini | 0.68 | 0.67 |
| Recipients, Top 1% | 37% | 37% |
| Recipients, Top 10% | 80% | 78% |
| Recipients, Gini | 0.87 | 0.87 |
| Both ends, Top 1% | 21% | 20% |
| Both ends, Top 10% | 59% | 56% |
| Both ends, Gini | 0.71 | 0.67 |
| Persistence (Spearman) | 0.78 | 0.73 |

## Before you write: five things to keep in mind

- Russia–Ukraine has fewer posts and wider 95% intervals. For reply − repost, it has 4,793 posts and an interval of −4.99 to 0.66. Israel–Palestine has 11,984 posts and an interval of −1.60 to −0.07. A wide interval with zero inside does not show that there is no gap.
- For reply − repost, the random networks go from −1.80 to −0.23 in Israel–Palestine, and the gap is inside. They go from −1.61 to 1.11 in Russia–Ukraine, and the gap is outside. This does not show that the topics differ. We did not test the difference between topics.
- Leaving out a single author moves the Russia–Ukraine reply − repost gap by 1.78 points. The full gap is −1.94 points, and that author has 629 of the posts. In Israel–Palestine, the biggest move is 0.21 points when leaving out 176 posts by one author.
- The two samples overlap. 1,157 of the 2,557 Russia–Ukraine accounts are also in the Israel–Palestine sample, so the second topic is not a fully independent test.
- Only reply − repost in Israel–Palestine is the primary test. Its gap is −0.82 points. Quotes are exploratory.

## Where each number comes from

- **Table 1.** `follow_only_*.json` uses `common_cohort_accounts` and `rq1.primary.{posts,authors}`. The shared counts use `topic_overlap.json` at `intersection.{accounts,posts,authors}`.
- **Table 2.** `follow_only_*.json` uses `posts`, `authors`, `estimate` and `author_bootstrap_pp.interval95` under `rq1.{primary,secondary.*,tier_b}`. `follow_null_*.json` supplies the primary row's `observed_gap`, `null_mean`, `null_interval_95`, `validated` and `tail_probability`. Other rows use the same keys under `contrasts` in `follow_null_exploratory_*.json`. The table with all accounts uses `follow_null_exploratory_all_*.json`.
- **Table 3.** `follow_only_*.json` uses `rq1.robustness.*` and each contrast's `leave_one_target_author_out`. Fixed effects use `follow_exploratory_*.json` at `{rq1,rq1_quote_minus_repost}.post_fixed_effect`.
- **Table 4.** `follow_only_*.json` uses the retained shares and `matched_random.mean` in `rq2.low_overlap_bridges.fold_orders[].removal_curve` and `top_share` and `gini` in `rq2.concentration`. `follow_exploratory_*.json` uses `rq2.fold_orders[]` for `removal_curve[].high_overlap` and `persistence.spearman`.
