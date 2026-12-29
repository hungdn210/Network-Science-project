# Related work

## Strong ties, weak ties and brokers

Granovetter argued that the strength of a tie goes together with the overlap of two people's friends [@granovetter1973]. Strong ties sit in dense groups, and the ties that connect different groups are usually weak. We borrow this idea and measure the overlap directly: two accounts are close if they follow many of the same accounts.

Burt looked at the people instead of the ties. Opinions are more alike within groups than between them, so a person who connects two groups sees more variety [@burt2004]. Our second question asks whether Bluesky has such accounts in the follow network. We only study their position.

Several measures describe an important position. Degree counts partners, and betweenness counts how many shortest paths pass through an account. They can disagree: Kitsak et al. found that the best spreaders in a network need not be its most connected nodes [@kitsak2010]. Another approach is to remove nodes and see what breaks. Albert et al. showed that networks with strong hubs survive random failures but are vulnerable when the hubs are removed [@albert2000]. This is why we compare bridging accounts with the most connected accounts, and not only with random ones.

## Communities and echo chambers

People tend to connect with others who are similar to them [@mcpherson2001]. In a network this shows up as communities, groups with many links inside and few between them. Modularity compares the share of links inside groups with the share expected from the degrees [@newman2004], and the Louvain method searches for a partition with high modularity [@blondel2008]. The result needs care. Good et al. showed that many different partitions of the same network can reach almost the same modularity [@good2010]. We therefore repeat the method and report how much the results differ.

Conover et al. applied community detection to political Twitter. Retweets split into two groups that matched the political left and right, while mentions formed one mixed group [@conover2011]. An et al. separated retweets, quotes and replies in partisan discussions about COVID [@an2024]. They also looked at different reactions within the same conversations. Both studies show that the kind of reaction matters, but neither asks how close the two accounts are in the follow network.

Cinelli et al. compared Facebook, Twitter, Reddit and Gab [@cinelli2021]. They describe an echo chamber by two features: users interact mostly with users of similar leaning, and information spreads mostly to such users. On Facebook and Twitter, users formed separate groups with similar leanings. On Reddit and Gab, most users belonged to one group with one leaning. We measure only a part of this. We know who follows whom and who reacts to whom, but not what the accounts believe or see. A reaction that stays inside a follow community is therefore not yet evidence of an echo chamber.

## Studies of Bluesky

Failla and Rossetti published the archive that we use [@failla2024]. Quelle and Bovet described the follow, reply, repost and like networks of the platform and found that they are highly clustered [@quelle2025]. They also classified posts about Israel and Palestine by stance. In both the follow and the reply network, users tended to be linked to others with similar views. Salloum et al. studied a later period, from December 2024 to May 2025 [@salloum2025]. Several political topics were strongly polarised, but the sides were very unequal, and in the most polarised topics the smaller side had only one or two percent of the users.

Not all results point to separation. Li and Chen compared reply networks on three platforms and found weaker echo chambers on Bluesky and Mastodon than on Truth Social [@liChen2026]. These studies use different reactions, topics and periods, so their results are hard to compare directly.

The study closest to ours is by Failla, Mesina and Rossetti [@faillaMesinaRossetti2026]. They ask how far attention travels in the follow graph. About 81% of interactions stay within two follow steps, compared with 22% in a null model based on degrees. They also find that a minority of users produces about three quarters of the attention that goes beyond followed accounts.

## What we add

We combine these lines of work in three ways. We compare how close repliers, reposters and quoters of the same post are to its author, so that the author and the content are fixed. We compare every community result with random networks that keep the degrees. Finally, we choose bridging accounts on one half of the reaction pairs and test them on the other half, because accounts chosen and tested on the same data would look important partly by chance.
