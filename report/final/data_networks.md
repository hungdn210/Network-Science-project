# Data and networks

## The archive

We use version 3 of the Bluesky Social Dataset [@faillaArchive; @failla2024]. It contains public posts from 17 February 2023 to 18 March 2024 and one snapshot of who follows whom. User names are replaced by numbers. The post archive has 233,079,055{{res:pass1_summary.invalid_rows.input_rows|0}} rows, and we set aside the 78{{res:pass1_summary.invalid_rows.rows|0}} that could not be read. The publisher also provides a file of interactions. For 0.85% of its rows the archive has no matching post, almost always because all posts of that account are missing.

## From posts to links

Every reaction becomes a directed link from the person who reacts to the author of the post. A reply points to the author of the post directly above it, which may differ from the author who started the thread. A quote points to the author of the quoted post, and a repost to the author of the shared post. We call the three kinds of links layers. A post that replies and quotes at once counts in both layers. We drop reactions to one's own posts. Reposts carry only the time of the original post, so we do not know when a repost happened.

## How we chose posts and accounts

A reaction belongs to a topic if the post it reacts to is in English and contains a term from our dictionary, such as *Gaza*, *Hamas* or *West Bank* for Israel–Palestine and *Ukraine*, *Donbas* or *Bakhmut* for Russia–Ukraine. Terms that are common in other contexts, such as *Israel*, *Russia* and *ceasefire*, do not select a post on their own. The dictionaries select 367,394{{res:pass2_diagnostics_v0.dictionary_counts.hits.israel_palestine.strict|0}} and 217,311{{res:pass2_diagnostics_v0.dictionary_counts.hits.russia_ukraine.strict|0}} posts.

Two further steps reduce the data (Table 1). We had set aside 30% of the topical posts to label political positions, and these posts and exact copies of their text stay out of the networks. We then keep only accounts that take part in all three layers, as reactor or author, and the links among them. This leaves 7,222{{res:network_description_israel_palestine.common_cohort_accounts|0}} accounts for Israel–Palestine and 2,557{{res:network_description_russia_ukraine.common_cohort_accounts|0}} for Russia–Ukraine. The two groups share 1,157{{res:topic_overlap.intersection.accounts|0}} accounts.

| Reactions left after each step | Reply | Repost | Quote |
|---|---:|---:|---:|
| **Israel–Palestine** | | | |
| Post matches the topic | 164,801{{res:attrition_v0_israel_palestine.stages_1_to_6.topic_match.reply.events|0}} | 619,442{{res:attrition_v0_israel_palestine.stages_1_to_6.topic_match.repost.events|0}} | 43,259{{res:attrition_v0_israel_palestine.stages_1_to_6.topic_match.quote.events|0}} |
| Without posts set aside | 106,983{{res:attrition_v0_israel_palestine.after_evidence_exclusion.reply.events|0}} | 425,659{{res:attrition_v0_israel_palestine.after_evidence_exclusion.repost.events|0}} | 28,412{{res:attrition_v0_israel_palestine.after_evidence_exclusion.quote.events|0}} |
| Among accounts in all three layers | 52,595{{res:network_description_israel_palestine.layers.reply.events|0}} | 190,454{{res:network_description_israel_palestine.layers.repost.events|0}} | 21,572{{res:network_description_israel_palestine.layers.quote.events|0}} |
| **Russia–Ukraine** | | | |
| Post matches the topic | 52,217{{res:attrition_v0_russia_ukraine.stages_1_to_6.topic_match.reply.events|0}} | 184,208{{res:attrition_v0_russia_ukraine.stages_1_to_6.topic_match.repost.events|0}} | 12,949{{res:attrition_v0_russia_ukraine.stages_1_to_6.topic_match.quote.events|0}} |
| Without posts set aside | 34,411{{res:attrition_v0_russia_ukraine.after_evidence_exclusion.reply.events|0}} | 126,146{{res:attrition_v0_russia_ukraine.after_evidence_exclusion.repost.events|0}} | 8,461{{res:attrition_v0_russia_ukraine.after_evidence_exclusion.quote.events|0}} |
| Among accounts in all three layers | 12,393{{res:network_description_russia_ukraine.layers.reply.events|0}} | 45,750{{res:network_description_russia_ukraine.layers.repost.events|0}} | 5,273{{res:network_description_russia_ukraine.layers.quote.events|0}} |

*Table 1: Selection of reactions in the archive.*

<!-- TO ADD, one or two sentences: result of the topicality check (precision and recall per topic, with intervals) from `topicality-eval`. If it is not run by 3 January, state here that the check was coded but not evaluated. -->

## The follow network

The snapshot gives 144,580,966{{res:proximity_feasibility_israel_palestine.follow_index_edges|0}} follow links after removing duplicates and self-follows. We use it to measure how close two accounts are (Section 4). It has no dates, so a follow may be older or younger than a reaction. Our December 2026 sample, described below, has more recent follow lists.

## Describing the networks

For each layer we report reciprocity, clustering and degree assortativity. Each link counts once, however many reactions it contains. Reciprocity is the share of links whose reverse link also exists. The clustering coefficient is the average over all accounts, and accounts with fewer than two neighbours count as zero. Assortativity is the correlation between the degrees at the two ends of a link. For the last two we ignore direction.

Some of these values follow from the degrees alone. We therefore compare each network with 20 random networks from degree-preserving rewiring. We swap the targets of two randomly chosen links, ten times per link, and skip swaps that would create a self-link or a duplicate. Every account keeps its in- and out-degree.

## Why we do not use political labels

Our first plan was to label the political side of each account. Before labelling, we defined that we would switch to the follow network if our agreement was too low. We required a Cohen's kappa of at least 0.60 [@cohen1960], with at least 10 accounts per category from each coder. Two of us then independently read up to 12 posts from each of 60 accounts per topic. We gave the same label to 26 accounts for Israel–Palestine and to 33 for Russia–Ukraine. Some categories were used too rarely to calculate kappa, so the requirement was not met. Most disagreements were about whether an account took a position at all. Thus, no result in this report uses the political labels.
