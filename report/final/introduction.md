# Introduction

A user who reacts to a post can reply to its author, repost it to their own followers, or quote it with a comment. These actions are often treated as different kinds of ties. In the Twitter networks around the 2010 US midterm elections, retweets formed two clearly separated political clusters, while mentions linked users across them [@conover2011]. Findings of this kind are usually read as evidence that endorsement stays within a community and that conversation reaches beyond it.

Such comparisons have a weakness that is easy to overlook. Replies and reposts are, for the most part, reactions to different posts. A news headline may collect many reposts and few replies, and a question the opposite. A difference between the reply network and the repost network can therefore come from the reactions or from the posts behind them. To separate the two, we compare people who reacted to the same post.

We make this comparison on Bluesky, using a public archive of posts, interactions and follow links from February 2023 to March 2024 [@faillaArchive]. Our main topic is English posts about Israel and Palestine, and posts about Russia and Ukraine serve as a second topic. The archive tags language only from 28 June 2023, so our posts start on that date. Each reaction is a directed tie from the reactor to the author, and we ask where this tie sits in a second network, the follow network. If the two accounts follow many of the same accounts, the tie is embedded in a shared neighbourhood. If they share few, it spans distant parts of the network, much like Granovetter's weak ties [@granovetter1973].

We ask two questions.

**RQ1.** Among reactions to the same post, how embedded are reply ties compared with repost ties?

**RQ2.** Is contact between distant parts of the follow network concentrated on a few bridging accounts, and do these accounts keep this role on data that was not used to find them?

Holding the post fixed changes the picture. Pooled over posts, reply ties look clearly more embedded than repost ties. On the same post the difference falls below one percentile point and is of the size that degree-preserving random networks produce, so much of the pooled difference reflects which posts people react to. Among accounts that use all three reactions, quote ties rank below repost ties by more than the random networks produce, but the primary test on a week of new data that we collected ourselves did not repeat this. For RQ2, a small set of accounts carries a large share of distant contact, also on held-out links, yet removing the most connected accounts cuts a similar share, so we cannot separate bridging from degree.

The study makes three contributions. It compares reaction types on the same post, which fixes the author and the content. The closest earlier work on Bluesky measures how much attention reaches beyond existing follow ties and whether it leads to new follows [@faillaMesinaRossetti2026]; it includes the reaction type as a covariate but neither compares reactions to the same post nor counts shared neighbours. Second, the study tests each pattern against a null model that keeps the degrees of the follow network. Finally, it evaluates bridging accounts on held-out links and repeats the quote comparison on data that we collected after fixing how to read it.

Our first design was different. We had planned to label the political side of each account and measure interaction across sides. Two of us labelled the same accounts independently, and their agreement was too low to use. Following a rule written down in advance, we moved to the follow network, which needs no labels. We report this step because it shows how hard it is to infer a political position from a handful of short posts.

Section 2 reviews related work. Sections 3 and 4 describe the data and the methods, Section 5 presents the results, Section 6 discusses them, and Section 7 covers the limitations.
