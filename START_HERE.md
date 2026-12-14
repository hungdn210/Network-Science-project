# Start here: our project in five minutes

*For Nicola and Claudio. Written on 10 December 2026.*

The same story with pictures: [slides for 14 December](report/slides/check_in_2_2026-12-14.pdf) and [what Harry says, with likely questions](report/slides/check_in_2_script_2026-12-14.md). The results below are first results and may still change a little.

## What we ask

When people react to a post on Bluesky, some **reply**, some **repost** and some **quote**. Who are these people in the follow network?

- **RQ1.** On the same post, are people who reply closer to the author than people who repost?
- **RQ2.** Do a few accounts carry most of the contact between people who are far apart?

"Close" means that two people follow many of the same accounts. Our main topic is Israel–Palestine. We repeat everything for Russia–Ukraine.

## Our data

| Network | A link means | Who works on it |
|---|---|---|
| Reactions: reply, repost, quote | A reacted to B's post | Nicola |
| Follows | A follows B | Claudio |

RQ1 and RQ2 put the two together: we take a reaction, and then we look at how close the two people are in the follow network.

## How we measure closeness

For each pair we count the accounts that both people follow. Someone who follows 5,000 accounts shares many follows with everybody. So we rank each pair among pairs with follow lists of similar size. The score goes from 0 (far) to 100 (close).

## What we found

All numbers are for Israel–Palestine.

**The reaction networks (Nicola).** 22% of reply links go both ways. In random networks with the same degrees, it is only 2%. For reposts it is 4% against 1%. So replies look like conversations.

**RQ1.** If we mix all posts, people who reply look 4.5 points closer to the author. But that compares different posts. On the same post, the difference is only −0.8 points, and random follow networks give the same. So **replies look like reposts**. **Quotes are a bit different:** people who quote are about two points further away than people who reply, and random networks do not give that. Compared with people who repost, the gap is −1.8 points for accounts that use all three reactions, but only −0.4 for all accounts. These results on quotes are exploratory.

**Conflict posts against ordinary posts.** On ordinary English posts, people who reply are about 2 points closer to the author than people who repost. On posts about the conflicts, this difference is gone. So posts about the conflicts seem to get replies from people who are further away. Random networks do not give that. This is also exploratory.

![RQ1: the real network against random networks](figures/follow_rq1_null_contrasts_israel_palestine_slide.png)

**RQ2.** We rank accounts by how many far-away people they connect with. We do this on one half of the data and test it on the other half. Without the top 1% of these accounts, we lose 41% of the links between distant people. Without the 1% most connected accounts, we lose 38%. So **a few hubs carry much of the distant contact**.

![RQ2: links that remain after we remove accounts](figures/follow_rq2_israel_palestine_slide.png)

## What comes next

| Who | What | Until |
|---|---|---|
| Claudio | Communities in the follow network, then bridging accounts and centralities | 16 and 20 December |
| Nicola | Compare Russia–Ukraine with Israel–Palestine | 20 December |
| Harry | Collect new Bluesky posts (11–17 December) and test the quote result again | 21 December |
| All | First draft of the report | 27 December |

## Where to read more

- [RQ1 methods](report/final/methods_rq1.md) and [RQ1 results](report/final/results_rq1.md): drafts for the report. Tags like `{{res:...}}` show where a number comes from.
- [Israel–Palestine and Russia–Ukraine side by side](docs/topic_comparison.md): for Nicola's comparison of the two topics.
- [Analysis plan](analysis_plan.md), section 13: the rules we fixed before we saw the results.
- `results/follow_only_*.json` and `results/follow_null_*.json`: all numbers for both topics.
- The files in `report/draft/` describe our **old** design with political sides. Please don't use them to understand the project.
