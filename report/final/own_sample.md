# Data: our own sample

The archive has two weaknesses for our question. Its follow lists were saved after the posts, in some cases about eight months later. And we added the random-network test for quotes after we had seen the first results. We therefore collected a second, smaller sample ourselves. We wrote down the rules before we computed any score.

Bluesky offers a free public stream of all new posts and reposts. From this stream we took posts in English, published from 11 to 17 December 2026, that contain at least one term of our dictionary. A program checks the text in memory and does not store it. For each post we kept the replies, reposts and quotes of the following forty-eight hours. We then downloaded the public follow lists of the authors and of their reactors, with at most ten reactors per post and reaction type. The follow lists are at most two weeks younger than the posts.

The score, the same-post comparison, the intervals and the null model are those of the archive. One thing is different. A week is too short for most accounts to take part in all three reactions, so the main test uses all accounts. We repeat it with the accounts that do take part in all three, because this matches the archive analysis.

We fixed how to read the result. The archive finding on quotes is **repeated** if the whole 95% interval of the quote minus repost gap lies below zero and the gap also lies below the range of the random networks. It is **partly repeated** if the gap is negative and one of the two holds. Otherwise it is **not repeated**.

<!-- RESULT, after 20 December: posts, authors and share of accounts with a follow list. The quote minus repost gap with its interval and null range, for all accounts and for the cohort, and the reading by the rule above. Source: results/live_2026_israel_palestine.json. -->

<!-- Russia–Ukraine only if its follow lists could be downloaded in time. -->
