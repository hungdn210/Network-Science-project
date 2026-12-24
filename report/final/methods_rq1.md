# Methods: embeddedness of reaction ties

## Shared follows as tie strength

Let $A$ be the adjacency matrix of the follow network, with $A_{ui}=1$ if account $u$ follows account $i$. For a reactor $u$ and an author $a$, the number of accounts that both follow is

$$
c_{ua} = (AA^{\top})_{ua}.
$$

A pair with a large $c_{ua}$ sits in a common neighbourhood, and we call the tie between them embedded.

The raw count is hard to compare, because accounts that follow thousands of others share many follows by chance. We therefore rank each pair among pairs with follow lists of similar size. We sort the two list sizes of a pair, place each on a base-two logarithmic scale, and group pairs that fall in the same cell. Cells with fewer than 100 pairs are merged with their neighbours. The **embeddedness score** of a pair is the percentage of pairs in its cell that share fewer follows, counting ties as one half. It runs from 0 to 100. A score of 50 is typical for the list sizes. We remove a direct follow between the two accounts before counting, so that the score measures shared neighbours only.

## The same-post comparison

We keep accounts that take part, as reactor or as author, in all three reaction layers. This leaves 7,222{{res:follow_only_israel_palestine.common_cohort_accounts|0}} accounts for Israel–Palestine and 2,557{{res:follow_only_russia_ukraine.common_cohort_accounts|0}} for Russia–Ukraine, so that no difference between layers can come from accounts that appear in one layer only.

For each post $p$ with at least one scored replier and one scored reposter, we take

$$
d_p = \overline{s}_{\text{reply}}(p) - \overline{s}_{\text{repost}}(p),
$$

the mean score of its repliers minus the mean score of its reposters. The estimate is the average of $d_p$ over posts, with each post counted equally. A negative value means only that repliers rank lower than reposters; both groups can still score above 50, and they need not share fewer follows in raw counts. Because both groups react to the same post, the author, the content and the time of posting are the same for both.

Posts by the same author are not independent. We therefore compute intervals by resampling whole authors 999 times. The primary test is fixed in advance: Israel–Palestine, reply minus repost, all cohort reactors. We repeat the comparison for pairs with no direct follow link in either direction, for quotes, and under six alternative choices of sample and score.

## A null model with fixed degrees

Some of the gap may come from degrees alone. Accounts that reply often may follow more accounts, or more popular ones, than accounts that repost often, and this changes how many follows they share with anyone. Our null model asks whether the gap would appear if every account followed as many accounts as it really does, and every followed account kept its number of followers among them, with the links otherwise placed at random.

We represent the follow lists of the cohort as a binary matrix, with cohort accounts as rows and all accounts they follow as columns. We randomise it with Curveball trades, which exchange the follows that two accounts do not share [@strona2014; @carstens2018]. Each trade keeps every row sum and column sum. This is the configuration model for two-mode networks, sampled by a Markov chain, and it plays the role of degree-preserving rewiring. The reactions stay as they are.

We run four chains. Each starts with 20 trades per account and then takes 250 networks, 5 trades per account apart, which gives 1,000 random networks. In each one we recompute all scores and the same-post gap. Since only cohort accounts are rewired, the null and the observed value it is compared with both use cohort pairs as the reference for the score. This changes the observed gap only slightly. We report the mean of the null gaps, their central 95% interval, and a two-sided tail probability. The plan covered the primary comparison only. After seeing the first results we computed the secondary comparisons on the same random networks. The comparisons on all accounts use a separate set of 1,000 networks with the same settings, with every account of the reaction layers that follows someone as a row (78,716{{res:follow_null_exploratory_all_israel_palestine.rows|0}} for Israel–Palestine). All of these results are exploratory. We had set the checks in advance: exact degrees and no self-follows in every network, a Gelman–Rubin statistic of at most 1.05, and an effective sample size of at least 400.

The interval from resampling authors and the null model answer different questions. The first tells us how much the estimate would vary with other authors. The second tells us what degrees alone would produce. A gap can differ from zero and still be no larger than the degrees imply.
