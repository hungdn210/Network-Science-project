# Methods: communities and bridging accounts

## Communities in the follow network

We look for communities among the 7,222{{res:follow_communities_israel_palestine.partition.accounts|0}} Israel–Palestine and 2,557{{res:follow_communities_russia_ukraine.partition.accounts|0}} Russia–Ukraine accounts that take part in all three reactions. Two accounts are linked if at least one follows the other. This gives 467,216{{res:follow_communities_israel_palestine.partition.follow_links|0}} and 119,469{{res:follow_communities_russia_ukraine.partition.follow_links|0}} links.

Modularity measures how well a partition separates the network [@newman2004]:

$$
Q = \sum_{c} \left[ \frac{L_c}{m} - \left( \frac{d_c}{2m} \right)^2 \right],
$$

where $m$ is the number of links, $L_c$ the number of links inside community $c$, and $d_c$ the sum of the degrees in $c$. The second term is the share of links that we expect inside $c$ if links are placed at random with the same degrees.

We use the Louvain method [@blondel2008] with resolution 1. It moves accounts between communities as long as $Q$ grows, merges each community into one node, and repeats. The result depends on the order of the accounts, so we run it ten times, with seeds 1 to 10, and keep the run with the highest $Q$.

We check the partition in two ways. First, we compare all pairs of runs with the adjusted Rand index [@hubert1985]. It is 1 if two partitions are the same and about 0 if they agree only by chance. Second, we compare $Q$ with ten random networks, because Louvain finds communities even where there is no real group structure. We make them by swapping the ends of random link pairs, ten swaps per link, so that every account keeps its degree, and run Louvain once on each.

## Crossing between communities

A reaction pair crosses if the reactor and the author belong to different communities. For each reaction we count every pair of reactor and author once and report the share of pairs that cross.

Many pairs would cross even if people ignored the communities. For each reaction we therefore sample random directed networks in which every account keeps its number of partners as reactor and as author [@berger2010]. The communities stay fixed. Four chains give 2,048 networks per reaction, and we report the mean share.

We also repeat the same-post comparison of Section 4 with the share of reactors from another community as the outcome. The quote comparison and the results on all ten Louvain runs were added later and are exploratory. We have no random reference for these same-post gaps.

One limit remains. A follow link pulls two accounts towards the same community, and people often react to accounts they follow. Less crossing than chance can therefore partly reflect direct follow links.

## Bridging accounts

For RQ2 we call a reaction pair distant if its follow overlap is at or below the median of pairs with similar list sizes (Section 4). We split all pairs of accounts at random into two halves. Both directions of a pair and all its reactions stay in the same half.

On the first half we rank accounts by their number of distinct distant partners, as reactor or author. The top accounts are our bridging accounts. On the second half we remove the top 1%, 2%, 5% and 10% and measure the share of distant links that remains. A link is lost if one of its two accounts is removed. Then we swap the halves.

We compare this with two other removals of the same size: the accounts with the most links in the first half, and 500 random draws of accounts with similar in- and out-degree. We planned to claim a special role for bridging accounts only if their removal cut more distant links than the matched random removals. This matching failed, because too few other accounts are as active as the bridging accounts. The random draws are therefore ordinary accounts. We make no such claim and use the most connected accounts as the main comparison.

We describe concentration by the share of distant links held by the top 1% and 10% of accounts and by the Gini coefficient, which is 0 if all accounts hold equally many.

Three further checks are exploratory. We count how many close links the same removals cut. We test whether an account's share of distant partners is similar in both halves. Finally, among accounts with similar numbers of partners, we compare those with a high and a low share of distant partners in one half on the other half, against the null model of Section 4.

<!-- CLAUDIO: replace the next sentence if the centrality checks are done by 3 January (plan, section 12, rows of 12 and 22 December). -->
The plan also asked for rank correlations of the bridging score with degree, betweenness and PageRank, and for the centralisation of betweenness. We did not complete these checks.
