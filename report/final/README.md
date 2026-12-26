# Final report sections

These files describe the follow-only design of `analysis_plan.md`, section 13. They replace the older drafts in `report/draft/`, which still describe the stance design.

The course asks for 7,000 to 8,500 words, or 12 to 15 pages in the OLAT template, ending with an authorship statement. On 23 December Phi Hung Nguyen's sections were cut to the budget below and their details moved to `supplement.md`. "Now" counts the words of the rendered prose on 24 December, without table lines, comments and the draft note in `author_contributions.md`. The budget leaves about 3,900 words for the sections still to write, so please keep to your rows.

| Section | File | Owner | Budget | Now |
|---|---|---|---:|---:|
| Abstract | `abstract.md` | Phi Hung Nguyen | 205 | 203 |
| 1 Introduction | `introduction.md` | Phi Hung Nguyen | 665 | 662 |
| 2 Related work | to write | Claudio | 750 | — |
| 3 Data and networks | to write | Nicola | 650 | — |
| 3 Data: our own sample | `own_sample.md` | Phi Hung Nguyen | 490 | 464 |
| 4 Methods: embeddedness, same-post comparison, null model | `methods_rq1.md` | Phi Hung Nguyen | 785 | 785 |
| 4 Methods: communities and bridging accounts | to write | Claudio | 750 | — |
| 5 Results: network description, Russia–Ukraine | to write | Nicola | 500 | — |
| 5 Results: RQ1, including December | `results_rq1.md` | Phi Hung Nguyen | 1,135 | 1,135 |
| 5 Results: communities and RQ2 | to write | Claudio | 700 | — |
| 6 Discussion | `discussion.md` | Phi Hung Nguyen, Claudio | 630 + 130 | 629 |
| 6 Conclusion | `conclusion.md` | Phi Hung Nguyen, Claudio | 140 | 139 |
| 7 Limitations, ethics and availability | to write | Nicola | 450 | — |
| Author contributions | `author_contributions.md` | all | 130 | 125 |
| **Total** | | | **8,110** | |

`supplement.md` holds the robustness tables, the December details and the planned checks (S1 to S8), about 3,100 words without tables. It does not count towards the 7,000 to 8,500 words.

**Network description.** Since 24 December `network-description` uses the same accounts as `follow-only` (7,222 for Israel–Palestine and 2,557 for Russia–Ukraine). Before, it still applied the evidence threshold of the stance design. Its link counts, reaction counts, reciprocity and shares of accounts with degree zero agree with Nicola's network table in all six layers. Its degrees count reactions, whereas the maximum degrees in the table count distinct partners. Clustering, assortativity and the random-network columns of the table come from Nicola's own script, which still has to be added to the repository, as does the script behind the weekly archive ranges in `analysis_plan.md`, section 16.4.

Numbers carry a source tag such as `{{res:file.path|1}}`. Check them with `python -m wtad check-report report/final/<file>.md` for all nine files: the seven sections above, `author_contributions.md` and `supplement.md`. Add `--render <output>` for a clean copy. The check also warns about numbers without a tag. After you have read each warning and decided that the number needs no tag, for example a date or a section number, add `--allow-warnings` to render anyway. Errors still stop the render.

**Numbers without a tag.** Some numbers are derived from stored values and cannot carry a tag:

- 41% and 38% in the abstract: one minus targeted_retained_share and one minus high_degree_retained_share in follow_only_israel_palestine.rq2.low_overlap_bridges.fold_orders.0.removal_curve.0 (0.5924 and 0.617).
- Four and seven in the caption of Table 2 (`results_rq1.md`) and of the December table in `supplement.md`: counts of null draws with undefined_pairs above zero in results/live_2026_israel_palestine.json and results/live_2026_russia_ukraine.json (4 and 7 of 1,000). The supports, random-network means and tail probabilities of every December comparison, the secondary ones and the cohort ones included, are in results/live_2026_*.json. Supplement S4 lists them.
