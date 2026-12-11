# Introduction

People can react to a post on social media in several ways. They can reply to the author, repost the post to their own followers, or quote it with a comment. These actions may connect different people. On Twitter, the network of retweets around the 2010 US elections split into two political camps, while the network of mentions joined them [@conover2011]. Results like this suggest that some reactions stay inside a social circle and others reach out of it.

There is a difficulty with such comparisons. People who reply and people who repost are usually reacting to different posts. A news headline may collect many reposts and few replies, and a question may do the opposite. A difference between the reply network and the repost network can therefore come from the reactions or from the posts. To separate the two, we need to compare people who reacted to the same post.

We make this comparison on Bluesky, using a public archive of posts and follow links from February 2023 to March 2024 [@faillaArchive]. We study English posts about Israel and Palestine, and repeat the analysis on posts about Russia and Ukraine. Posts in the archive carry a language tag from 28 June 2023 on, so our posts start on that day. Each reaction is a directed link from the person who reacts to the author of the post. We then look at where this link sits in a second network, the follow network. If two accounts follow many of the same accounts, the link between them is embedded in a shared neighbourhood. If they share few, the link connects distant parts of the network. Granovetter called the second kind weak ties, and argued that they carry information between groups [@granovetter1973].

We ask two questions.

**RQ1.** Among reactions to the same post, how embedded are reply ties compared with repost ties?

**RQ2.** Is contact between distant parts of the follow network concentrated on a few bridging accounts, and do these accounts keep this role on data that was not used to find them?

The answers are simpler than a first look suggests. When all posts are mixed, reply ties look clearly more embedded than repost ties. On the same post, the difference almost disappears, and random follow networks with the same degrees produce the same small gap. The difference between the two reaction networks mostly reflects which posts people react to. Quotes are the exception. People who quote a post share slightly fewer follows with its author than people who reply to it, and random networks with the same degrees do not give this. For the second question, a small number of accounts do carry a large share of distant contact. They are largely the accounts with the most connections overall, and knowing which accounts have the most distant partners adds little.

We make three contributions. First, we compare reaction types on the same post, which keeps the author and the content fixed. Earlier work on Bluesky measures how far interactions reach but pools the reaction types [@faillaMesinaRossetti2026]. Second, we test each pattern against a network that keeps the degrees of the follow network and randomises the rest. Third, we check the bridging accounts on held-out links.

Our first design was different. We planned to label the political side of each account and measure interaction across sides. Two coders labelled the same accounts independently, and their agreement was too low to use. Following a rule that we had written down in advance, we moved to the follow network, which needs no labels. We report this failure with the data, because it shows how hard it is to read a political position from a few short posts.

The next section reviews related work. We then describe the data, the methods and the results, and close with limitations.
