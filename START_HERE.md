# Start here: our project in five minutes

*For Nicola and Claudio. Written on 10 December 2026, updated on 24 December.*

The same story with pictures: [slides for 14 December](report/slides/check_in_2_2026-12-14.pdf) and [what Phi Hung Nguyen says, with likely questions](report/slides/check_in_2_script_2026-12-14.md). The results below are first results and may still change a little.

## New on 22 December: our own December sample

We collected one week of new posts (11–17 December), their reactions in the 48 hours after each post, and the follow lists of their authors and reactors. The rules were fixed in the [analysis plan](analysis_plan.md), section 14, before any score. Section 16 adds two exploratory measures, plain overlap and community crossing, written before they were computed.

- **Quote result (primary: Israel–Palestine, all accounts): not repeated.** Quote minus repost is −1.03 points (95% interval −2.63 to 0.52), inside the range of random networks. Among accounts that use all three reactions it is partly repeated: −1.41 (−4.29 to 1.05), below the random range, but the interval includes zero. Russia–Ukraine, a replication without a fixed reading, does not show it. As Nicola predicted, one week is imprecise: both Israel–Palestine values lie within the ranges of the five archive weeks with enough posts.
- **Reply minus quote: not repeated** in either topic.
- **Reply minus repost** (a planned secondary comparison; we fixed no repeat criterion for it): in Israel–Palestine the estimate is more negative than in the archive, −2.67 points, below the random range. Plain overlap after the length correction and community crossing point the same way (replies cross 7.8 points more often than reposts), but they use the same observations. In Russia–Ukraine it is −1.43, inside the random range, and crossing points the other way. We only report it.
- **Communities on December follows** (new Louvain partitions: Israel–Palestine seed 6, Russia–Ukraine seed 9; the archive results use Claudio's partition, run 6 in both topics): all reactions cross far less often than chance, as in the archive. Relative to chance, Israel–Palestine reposts and quotes cross less than in any archive week, and Russia–Ukraine replies and reposts cross more. The comparison is rough, because the accounts, the follow dates and the chance model differ, so it does not show a change over time.

Text: [own sample](report/final/own_sample.md) and the section "A second test on new posts" in [RQ1 results](report/final/results_rq1.md). Numbers: `results/live_2026_*.json`.

## What we ask

When people react to a post on Bluesky, some **reply**, some **repost** and some **quote**. Who are these people in the follow network?

- **RQ1.** Among reactions to the same post, how embedded are reply ties compared with repost ties?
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

**RQ1.** If we mix all posts, people who reply look 4.5 points closer to the author. But pooling gives a post more weight in whichever reaction attracts more reactors. On the same post, the difference is only −0.8 points, and random follow networks with the same degrees give a gap of this size. So **the gap between replies and reposts is small, and random networks give gaps of this size**. **Quotes are a bit different:** people who quote are about two points further away than people who reply, and random networks do not give that. Compared with people who repost, the gap is −1.8 points for accounts that use all three reactions, but only −0.4 for all accounts. These results on quotes are exploratory.

**Conflict posts against ordinary posts.** On ordinary English posts, people who reply are about 2 points closer to the author than people who repost. On posts about the conflicts, this difference is gone. So posts about the conflicts seem to get replies from people who are further away. Random networks do not give that. This is also exploratory.

![RQ1: the real network against random networks](figures/follow_rq1_null_contrasts_israel_palestine_slide.png)

**RQ2.** We rank accounts by how many far-away people they connect with. We do this on one half of the data and test it on the other half. Without the top 1% of these accounts, we lose 41% of the links between distant people. Without the 1% most connected accounts, we lose 38%. So **both rankings remove similar shares of the distant links**. This does not show that they are the same accounts, and the planned comparison with random accounts of similar degree could not be made.

![RQ2: links that remain after we remove accounts](figures/follow_rq2_israel_palestine_slide.png)

## What comes next

| Who | What | Until |
|---|---|---|
| All | First draft of every report section | 27 December |
| Phi Hung Nguyen | Full draft put together | 31 December |
| Claudio | One reference list; comments on Nicola's sections | 3 January |
| Nicola | Add the scripts behind the network table and the weekly archive ranges to the repository, so that a rebuild can reproduce them | 3 January |
| Phi Hung Nguyen | Clean rebuild of all numbers and figures | 3 January |
| All | Slides 4 January, rehearsals 5 and 7 January, recording 8 January | 8 January |
| All | Internal submission | 10 January |

## Where to read more

- [RQ1 methods](report/final/methods_rq1.md) and [RQ1 results](report/final/results_rq1.md): drafts for the report. Tags like `{{res:...}}` show where a number comes from.
- [Israel–Palestine and Russia–Ukraine side by side](docs/topic_comparison.md): for Nicola's comparison of the two topics.
- [Analysis plan](analysis_plan.md), section 13: the rules we fixed before we saw the results.
- `results/follow_only_*.json` and `results/follow_null_*.json`: all numbers for both topics.
- The files in `report/draft/` describe our **old** design with political sides. Please don't use them to understand the project.
