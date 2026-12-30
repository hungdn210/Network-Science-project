# Results: the reaction networks and Russia–Ukraine

## The three reaction networks

| | Accounts | Links | Reciprocity | Clustering | Assortativity |
|---|---:|---:|---:|---:|---:|
| **Israel–Palestine** | | | | | |
| Reply | 6,598{{res:network_description_israel_palestine.layers.reply.active_accounts|0}} | 37,307{{res:network_description_israel_palestine.layers.reply.directed_pairs|0}} | 0.217{{res:network_description_israel_palestine.layers.reply.reciprocity|3}} (0.019) | 0.075 (0.052) | −0.115 (−0.087) |
| Repost | 7,029{{res:network_description_israel_palestine.layers.repost.active_accounts|0}} | 116,146{{res:network_description_israel_palestine.layers.repost.directed_pairs|0}} | 0.044{{res:network_description_israel_palestine.layers.repost.reciprocity|3}} (0.014) | 0.198 (0.157) | −0.223 (−0.227) |
| Quote | 6,948{{res:network_description_israel_palestine.layers.quote.active_accounts|0}} | 18,596{{res:network_description_israel_palestine.layers.quote.directed_pairs|0}} | 0.015{{res:network_description_israel_palestine.layers.quote.reciprocity|3}} (0.003) | 0.042 (0.037) | −0.150 (−0.146) |
| **Russia–Ukraine** | | | | | |
| Reply | 2,217{{res:network_description_russia_ukraine.layers.reply.active_accounts|0}} | 7,483{{res:network_description_russia_ukraine.layers.reply.directed_pairs|0}} | 0.137{{res:network_description_russia_ukraine.layers.reply.reciprocity|3}} (0.011) | 0.079 (0.051) | −0.109 (−0.118) |
| Repost | 2,427{{res:network_description_russia_ukraine.layers.repost.active_accounts|0}} | 19,564{{res:network_description_russia_ukraine.layers.repost.directed_pairs|0}} | 0.041{{res:network_description_russia_ukraine.layers.repost.reciprocity|3}} (0.008) | 0.153 (0.100) | −0.179 (−0.198) |
| Quote | 2,334{{res:network_description_russia_ukraine.layers.quote.active_accounts|0}} | 4,089{{res:network_description_russia_ukraine.layers.quote.directed_pairs|0}} | 0.006{{res:network_description_russia_ukraine.layers.quote.reciprocity|3}} (0.000) | 0.017 (0.011) | −0.176 (−0.173) |

*Table 2: The networks in the archive. Brackets: mean of 20 random networks with the same degrees.*

Replies go both ways far more often than the other reactions. For Israel–Palestine, 22% of reply links are returned, against 2% in the random networks. For reposts it is 4% and for quotes 1.5%. Replies look like conversations, while reposts and quotes mostly run in one direction.

Attention is unequal in every layer (Figure 1). In the Israel–Palestine repost network, 1,230 accounts reposted the most popular account, and 41% of the accounts received no repost from the others.

![Degree distributions of the six reaction networks](figures/degree_distributions.png)

*Figure 1: Degree distributions on logarithmic scales. The degree counts distinct accounts.*

Clustering lies above the range of the random networks in all six cases, but the degrees account for a large part of it. Assortativity is negative everywhere: accounts with few links tend to connect to hubs. The random averages lie within 0.03 of every assortativity value, so this comes mostly from the degrees. Still, four of the six values fall outside the random range, most clearly for Israel–Palestine replies.

## Does Russia–Ukraine show the same patterns?

The structure of the networks is similar. Replies are again the most mutual layer, although only 14% of them are returned. The closeness results are less clear (Table 3).

When every reaction counts once, repliers score 4.5{{res:follow_exploratory_israel_palestine.rq1.equal_reactor_weights.estimate|1}} points above reposters for Israel–Palestine. For Russia–Ukraine the pooled gap is −0.13{{res:follow_exploratory_russia_ukraine.rq1.equal_reactor_weights.estimate|2}} (−2.93{{res:follow_exploratory_russia_ukraine.rq1.equal_reactor_weights.author_bootstrap_pp.interval95.0|2}} to 2.79{{res:follow_exploratory_russia_ukraine.rq1.equal_reactor_weights.author_bootstrap_pp.interval95.1|2}}), so we cannot show that the same-post comparison removes a pooled difference here too.

| Russia–Ukraine, same post | Archive, all three reactions | December, all three reactions | December, all accounts |
|---|---:|---:|---:|
| Reply minus repost | −1.94{{res:follow_only_russia_ukraine.rq1.primary.estimate|2}} (−4.99{{res:follow_only_russia_ukraine.rq1.primary.author_bootstrap_pp.interval95.0|2}} to 0.66{{res:follow_only_russia_ukraine.rq1.primary.author_bootstrap_pp.interval95.1|2}}) | −0.51{{res:live_2026_russia_ukraine.estimates.cohort_reply_minus_repost.estimate|2}} (−2.63{{res:live_2026_russia_ukraine.estimates.cohort_reply_minus_repost.author_bootstrap_pp.interval95.0|2}} to 2.11{{res:live_2026_russia_ukraine.estimates.cohort_reply_minus_repost.author_bootstrap_pp.interval95.1|2}}) | −1.43{{res:live_2026_russia_ukraine.estimates.reply_minus_repost.estimate|2}} (−2.48{{res:live_2026_russia_ukraine.estimates.reply_minus_repost.author_bootstrap_pp.interval95.0|2}} to −0.21{{res:live_2026_russia_ukraine.estimates.reply_minus_repost.author_bootstrap_pp.interval95.1|2}}) |
| Quote minus repost | −2.39{{res:follow_only_russia_ukraine.rq1.secondary.quote_minus_repost.estimate|2}} (−4.00{{res:follow_only_russia_ukraine.rq1.secondary.quote_minus_repost.author_bootstrap_pp.interval95.0|2}} to −0.46{{res:follow_only_russia_ukraine.rq1.secondary.quote_minus_repost.author_bootstrap_pp.interval95.1|2}}) | −0.02{{res:live_2026_russia_ukraine.estimates.cohort_quote_minus_repost.estimate|2}} (−1.64{{res:live_2026_russia_ukraine.estimates.cohort_quote_minus_repost.author_bootstrap_pp.interval95.0|2}} to 1.61{{res:live_2026_russia_ukraine.estimates.cohort_quote_minus_repost.author_bootstrap_pp.interval95.1|2}}) | −0.66{{res:live_2026_russia_ukraine.estimates.quote_minus_repost.estimate|2}} (−2.04{{res:live_2026_russia_ukraine.estimates.quote_minus_repost.author_bootstrap_pp.interval95.0|2}} to 0.85{{res:live_2026_russia_ukraine.estimates.quote_minus_repost.author_bootstrap_pp.interval95.1|2}}) |

*Table 3: Gaps in the embeddedness score, in percentile points, with 95% intervals. "All three reactions" keeps only accounts that take part in every layer.*

In the archive, the gap between replies and reposts lies outside the range of the random networks (p = 0.03{{res:follow_null_russia_ukraine.tail_probability|2}}), unlike for Israel–Palestine. We do not read this as a difference between the topics. The interval includes zero, and one author wrote 629{{res:follow_only_russia_ukraine.rq1.primary.leave_one_target_author_out.posts_removed|0}} of the 4,793{{res:follow_only_russia_ukraine.rq1.primary.posts|0}} posts. Leaving this author out changes the gap by 1.78{{res:follow_only_russia_ukraine.rq1.primary.leave_one_target_author_out.max_absolute_change_pp|2}} points, nearly its full size. In December the gap lies inside the random range for both groups of accounts.

<!-- Phi Hung Nguyen's exploratory run (team update, 25 December): without this author the gap is −0.16 and p = 0.56. Add this only after the numbers are in a results file. -->

Quotes looked similar to Israel–Palestine at first: in the archive, quoters rank below reposters. Two checks speak against relying on this. Plain follow overlap shows no gap (0.00{{res:plain_overlap.topics.russia_ukraine.contrasts.quote_minus_repost.jaccard.estimate|2}}, −0.18{{res:plain_overlap.topics.russia_ukraine.contrasts.quote_minus_repost.jaccard.interval95.0|2}} to 0.21{{res:plain_overlap.topics.russia_ukraine.contrasts.quote_minus_repost.jaccard.interval95.1|2}}), and the December sample shows none in either group of accounts. We therefore make no claim about quotes for Russia–Ukraine.

One result holds in both topics. In December, 46% of Russia–Ukraine reply pairs join two follow communities, against 69% by chance. For Israel–Palestine it is 40% against 77%. Reposts and quotes also cross less often than chance. The archive shows the same pattern (Section 5, communities).

Part of this reflects direct follows, which pull two accounts towards the same community. In a separate partition of the archive, 55% of all Israel–Palestine reply pairs cross, against 77% by chance. Without a direct follow it is 72% against 76%, so most of the difference is gone. For Russia–Ukraine it changes from 44% against 77% to 66% against 80%.

Russia–Ukraine is not a fully independent test, because 1,157{{res:topic_overlap.intersection.accounts|0}} of its 2,557{{res:network_description_russia_ukraine.common_cohort_accounts|0}} archive accounts also belong to the Israel–Palestine sample.
