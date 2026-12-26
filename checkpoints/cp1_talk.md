# CP1 walkthrough (Phi Hung Nguyen presents)

## Where we started and what changed

We set out to ask whether, on the same Bluesky post, replies connect people on opposite sides of a political debate more often than reposts do. That needed reliable stance labels. Our plan required two independent coders to reach Cohen's κ of at least 0.60 on development accounts, with at least ten accounts per category for each coder. If that failed, the plan switched to a follow-based design written before any results existed.

Nicola and Claudio coded the same 60 accounts per topic independently. They agreed on 26 of 60 for Israel–Palestine and 33 of 60 for Russia–Ukraine. Almost every disagreement was the same kind: one coder judged that sympathy alone does not reveal the specific policy position, and the other read the likely position. They put an account on opposite sides only once in 120 accounts. Each coder also found only two or three minority-side accounts, so the category rule could not be met even with perfect agreement. Development reliability therefore fails for both topics, and we follow the pre-stated branch. G2 records the branch formally on Tuesday. We have not yet computed any follow-based outcome.

## The questions we now answer

**RQ1.** Among reactions to the same post, how does follow-network overlap with the author differ between repliers and reposters? Is that gap different for Israel–Palestine and Russia–Ukraine posts than for matched general English-language posts from the same period? Quotes are a secondary comparison.

**RQ2.** Do accounts that reach low-overlap authors on one set of account pairs keep doing so on held-out pairs, more than similarly active accounts?

**S1** is a robustness check over time: does the pattern look the same before and after Bluesky opened to everyone on 6 February 2024?

## How we measure it

For a reactor and an author, we count the accounts both of them follow, leaving out their direct link. We turn that count into a percentile among pairs with similar follow-list sizes, because two people who follow thousands of accounts overlap by chance. Within each post we take the mean percentile of repliers minus that of reposters, then average over posts with equal weight. Holding the post fixed keeps the author and the content the same.

We show the result in two tiers: all reactors, and only reactors with no direct follow link to the author in either direction. The second tier answers the objection that reposters simply follow the author. The general English sample is matched on month, engagement and the author's follower count. If too few posts match well, that comparison is reported as exploratory.

## Data

We use the Failla–Rossetti Bluesky archive from February 2023 to March 2024, with a follow snapshot from around March 2024. In the common cohort, 11,984 Israel–Palestine posts have at least one measurable reply and repost, and 3,973 also have a quote. For Russia–Ukraine the counts are 4,793 and 1,264.

![Incoming and outgoing event degrees by interaction layer in the Israel–Palestine common cohort](../figures/network_degree_israel_palestine.png)

As pre-outcome context, the layers differ structurally. In the 3,177-account cohort prepared for the stance design, about 26% of distinct reply ties are reciprocated, compared with 7% for reposts and 2% for quotes, and incoming reposts have a long tail. We will redraw this figure on the follow-based cohort.

## What is new

The closest study, Failla, Mesina and Rossetti (2026), measures how far Bluesky interactions reach in the follow network for February to September 2023. They pool reaction types when measuring reach, work at the user–author pair level, study no political topics, and do not test bridging accounts on held-out data. We compare reaction types on the same post, contrast political and general posts, and test bridging on held-out pairs.

### Questions for the instructor

- Is the matched general English sample a sensible comparison, or would you prefer filtering out US politics as well?
- Is this scope sufficient for the project, given that a 2025 snapshot would only be an optional extension?
- Can we use the pinned archive for the course while the publisher's licence field is empty?
- Does today's check-in count as our first checkpoint, and which session should we use for the second? [CP1 decisions](cp1_decisions_to_ask.md)
