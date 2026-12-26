# Team update, 25 December 2026

*From Phi Hung Nguyen to Nicola and Claudio. Please read it and do the points in section 1 before our meeting on 29 or 30 December.*

Thanks, Nicola, for the three PDFs and the careful work. Everything below is on GitHub. Please pull before you start writing.

**1. What to do before our meeting on 29 or 30 December**

Nicola:
- `report/final/author_contributions.md`: is the sentence about you right? It lists only finished work; the note at the top lists what we add once it is done.
- `results/network_description_*.json`: the `network-description` command used an old filter from the stance design. It now uses the same accounts as your network table (7,222 and 2,557), and the link counts, reaction counts, reciprocity and shares of degree zero agree with your table in all six layers. Our maximum degrees count reactions, yours count distinct partners, so those differ on purpose.
- Your scripts: could you add the scripts behind your network table (clustering, assortativity and the random-network columns) and behind your weekly archive ranges, by 3 January? The rebuild cannot reproduce those numbers without them. Please put them in a separate branch, for example `nicola-extra`, without data files, word lists or account numbers, and we review them together.
- The topicality audit is still listed as open in the plan (section 12). If it will not be done by 3 January, tell me and the report states the omission.
- Russia–Ukraine for your section 5: in `results/follow_null_russia_ukraine.json` the primary gap, on the scale of the random networks (−2.32), lies outside their range (−1.61 to 1.11, p = 0.03; five other random seeds give 0.02), unlike Israel–Palestine. The interval from resampling authors still includes zero (−5.0 to 0.7), and leaving out one author with 629 posts moves the gap by 1.78 points. I checked the direction in an exploratory run on a rebuild copy (the results file stores only the size, so these two numbers are not in any results file yet): without that author the gap is −0.16, and with the random networks rerun without that author it lies well inside their range (p = 0.56). So the result outside the random range comes from one account. The next largest changes are 0.22 and 0.17, and in Israel–Palestine the largest is 0.21. If you want these numbers in the report, they have to go into a results file first, labelled exploratory. The report does not mention any of this yet, so please report it in your section.

Claudio:
- `report/final/author_contributions.md`: is the sentence about you right?
- Task 2 (crossing and bridging accounts): please send it when it is ready, or tell me when you expect it. The modularity comparison with random graphs and the centrality checks (plan section 12, row of 12 December) are also still open, with 3 January as the last date. If something in the package is unclear, just ask.
- Your Task 1 results are on GitHub in `results/follow_communities_*.json`, with the crossing nulls. The December crossing is in `results/live_2026_exploratory_*.json`.

Both of you:
- Please read the introduction, methods and results in `report/final/` and tell me where they do not fit your parts.
- Word budget: the course allows 7,000 to 8,500 words. My sections are cut, and the table in `report/final/README.md` gives each section its share. About 3,900 words are left for:
  - Nicola: data and networks 650, network description and Russia–Ukraine results 500, limitations, ethics and availability 450.
  - Claudio: related work 750, methods for communities and bridging 750, results for communities and RQ2 700, and two short parts of the discussion, 130 in total, marked with comments in `discussion.md`.
- The details I removed are in `report/final/supplement.md` (S1 to S8), which does not count towards the limit.
- Please tag every number with its source, for example `{{res:follow_only_israel_palestine.rq1.primary.estimate|2}}`, and run `python -m wtad check-report report/final/<file>.md`. The README explains how.
- `docs/results_guide.md` lists every result file, the command that writes it and where its main numbers are. Use it when you tag the numbers in your sections.
- Section order: at the moment the conclusion (6.1) comes before the limitations (Section 7). I suggest 6 Discussion, 7 Limitations, 8 Conclusion, so that the report ends with the conclusion and then the authorship statement. Is that fine with you?

**2. The December sample**

- The sample holds the posts of 11 to 17 December and their reactions in the 48 hours after each post, as planned. The stream connection missed 7.3 hours on 17 December. I replayed that span from the Bluesky relay with the same code, using the relay commit time, and recorded this in the plan. After the fill, the coverage counter reports all 216 hours. Each of the two relay runs logged one malformed operation because of a script error, which is now fixed. The log does not show which event it was, so we cannot tell whether an event was lost.
- We have complete follow lists for 15,339 of the 15,891 accounts we needed in Israel–Palestine and 21,475 of 21,977 in Russia–Ukraine (97% and 98%). Both topics passed the minimum sample size, so Russia–Ukraine is included.
- Nicola, you asked that we agree on the comparison before anyone computes it. I wrote it into the plan as section 16 (plain overlap and community crossing, with your weekly archive ranges as the yardstick) and pushed it before running the December outcome analyses.
- I ran the computations myself, so the raw reactions and follow lists stay on one machine. If you need another check, describe the calculation and I can return aggregate results.

**3. Results**

- **Quote minus repost, Israel–Palestine (the primary test of the December sample).** With all accounts it is not repeated: −1.03 points (95% interval −2.63 to 0.52), inside the range of the random networks. Among accounts that use all three reactions it is partly repeated: −1.41, below the random range, but the interval includes zero. Russia–Ukraine does not show it. Nicola, you were right that one week is imprecise: both values lie within the ranges of your five eligible archive weeks.
- **Reply minus quote**, read with the signs reversed, is not repeated in either topic.
- **Reply minus repost** had no repeat criterion. In Israel–Palestine it is more negative than in the archive (−2.67, below the random range), and plain overlap and community crossing point the same way, but they use the same observations. In Russia–Ukraine it is −1.43, inside the random range. We report it without a claim.
- **Communities on the December follow network** (Claudio's Louvain settings): all reactions cross community borders far less often than chance, as in the archive.
- **Conflict posts against ordinary posts (archive):** on ordinary posts repliers score 2.1 points above reposters, on Israel–Palestine posts the gap is close to zero, and the difference between the two, −2.41, is larger than any random network gives.

**4. Your points of 16 December**

- **Plain overlap.** Your archive point estimates agree with mine to the printed precision. It is in the supplement as an exploratory check, credited to you. The script is `scripts/rq1_plain_overlap.py`.
- **Crossing as "the divide".** I agree that it is one of our strongest results. My proposal: it goes into Claudio's communities section as a main descriptive result, with two caveats (part of it may come from direct follow links, and the Israel–Palestine communities are not very stable across seeds, mean adjusted Rand index 0.57). RQ1 stays the registered main test.
- **RQ2.** I would keep the registered removal test in the main text, without claiming that bridging accounts are special. Your whole-network reach test measures something else, so it would go next to it as a separate check. Claudio, RQ2 is your part, so please say if you see it differently.
- **Communities.** Please use Claudio's archive partition (run 6 of his ten runs in both topics) in `results/follow_communities_*.json`, so that all our numbers rest on the same communities.

**5. Dates**

- 29 or 30 December: first drafts of all sections, then a short meeting
- 31 December: I put the full draft together
- 3 January: I run the clean rebuild of all numbers and figures; Claudio's reference list; Nicola's scripts; comments on each other's sections. A test rebuild on 24 December went through: from the raw archive it took about 10 hours, 47 of the 51 result files came out identical, and the other 4 differ only in code hashes and file sizes.
- 4 January slides: I made a draft deck that follows the video outline, with my slides and a draft frame for each of yours (only numbers and figures from our results, marked DRAFT), and I will send it separately. Your slides and what you say on them are yours to write.
- 5 and 7 January rehearsals, 8 January recording
- 10 January: internal submission (the deadline is 11 January)

Could we have a short call on 29 or 30 December to agree on the storyline? Tell me which day suits you.

Phi Hung Nguyen
