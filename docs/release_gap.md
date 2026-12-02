# Coverage of the Failla–Rossetti v3 releases

The project uses the released post archive to identify topic text and join actions to target posts. The publisher's interaction CSV projects each included post onto six fields: user, reply author, thread-root author, repost author, quote author and the recorded minute. We compared these records as multisets after applying the publisher's author-field filter, so two identical rows count twice. A CSV-only row is an extra occurrence in that projection. [Versioned archive](https://zenodo.org/records/14669616) · [Audit method](task_reports/T11.md)

## Where the gap occurs

Of the **152,728,104** CSV rows, **1,296,785 (0.849%)** had no corresponding occurrence among the **151,431,319** qualifying post rows. Every qualifying post occurrence matched the CSV. The post archive contained **233,078,977** valid rows, 2,488,139 fewer than the 235,567,116 processed posts reported in the paper (1.06%). The CSV comparison uses only interaction rows, and the paper comparison uses all post rows. [Aggregate results](../results/release_gap.json) · [Data paper](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0310330)

| Account coverage | Affected accounts | CSV-only rows |
|---|---:|---:|
| No valid rows in the released post archive | 16,191 | 1,288,408 |
| At least one valid row in the released post archive | 2 | 8,377 |
| Total | 16,193 | 1,296,785 |

Accounts absent from the post archive account for **99.35%** of CSV-only rows. The median affected account was missing 6 rows, the 90th percentile was 108 and the 99th percentile was about 1,387. The maximum was 15,963. The ten most affected accounts accounted for 10.43% of the gap. Among the two accounts present in the archive, three missing rows had dates earlier than their observed timeline and 8,374 fell within it. The 78 parser failures were confined to one archive member. That member's account had 71 CSV-only rows, but their correspondence to individual invalid records is unknown. The account-wide pattern dominates the gap. [Account and parser summaries](../results/release_gap.json)

| Candidate layer | All CSV candidate actions | CSV-only candidate actions | Gap share |
|---|---:|---:|---:|
| Reply | 83,192,387 | 716,647 | 0.861% |
| Quote | 6,321,258 | 49,334 | 0.780% |
| Repost | 63,438,073 | 532,327 | 0.839% |

These counts use the presence of the corresponding author field, including author ID zero. Repost takes precedence over inherited reply and quote fields. An authored row with both target fields can count in two layers. The CSV-only combinations were dominated by reply plus thread-root (715,124 rows, 55.15%) and repost alone (452,788, 34.92%). The full breakdown is available by author-field combination. [Layer and combination counts](../results/release_gap.json)

![Monthly CSV volume and percentage of rows absent from the post archive](../figures/release_gap_monthly.png)

| Dates recorded by the CSV | All CSV rows | CSV-only rows | Gap share |
|---|---:|---:|---:|
| 12 weeks before 7 October 2023 | 35,238,437 | 295,172 | 0.838% |
| 12 weeks from 7 October 2023 | 53,962,321 | 462,851 | 0.858% |

The gap varied by month across the full archive. The independent-row Pearson diagnostic was χ² = 2,168.62 with 13 degrees of freedom. Its nominal p-value underflowed numerically and ignores dependence within accounts. The finite-archive monthly shares ranged from 0.836% to 0.863% between September and March. The aggregate weekly share was 0.842% in the week preceding 7 October and 0.874% in the week beginning on that date. The twelve-week comparison differed by 0.020 percentage points. These are checks on the entire archive across topics and layers. They leave open whether omitted accounts are concentrated in a political community. [Monthly and weekly denominators](../results/release_gap.json)

## What may explain the difference

In the release's `scripts.tar.gz`, `cleaning&processing/clean_data.py` defaults to writing `clean`. The CSV writer `interactions.py` reads from `clean` by default and skips unparseable lines. The sentiment enrichment script `add_sentiment.py` also defaults to reading `clean`, writes to `final_posts`, and skips JSON parsing failures while retaining records with missing sentiment as null. These defaults show distinct stages. The scripts allow their input paths to be overridden and the release contains no execution log linking the exact published outputs. Neither the scripts nor the file comparison identifies why specific records are absent. The paper's Table 1 reports 235,567,116 user posts after date, language and identifier processing, while its methods describe the sentiment augmentation after reporting that count. The published count and the v3 files therefore have different documented provenance. [Publisher scripts](https://zenodo.org/records/14669616/files/scripts.tar.gz?download=1) · [Data paper, processing and Table 1](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0310330)

## Consequences for the project

Treat the gap as a population coverage limitation. The stance of absent accounts cannot be measured, so one-sided loss cannot be excluded.

The CSV supplies a date and candidate endpoint fields. It cannot locate the specific target post, identify the topic, or recover language, stance and authoring context. Its repost dates are on the original post clock. Treat the estimated number of topical interactions that could be missing as a range from zero to the prefilter layer bound. The upper limit assumes all candidate rows could add an eligible interaction. It will overstate losses that fail self-edge, join, date, language, deduplication or stance checks. A row can carry both a reply and quote reference, so layer upper bounds need not sum to the CSV-only row count.

Those bounds cover actions represented in the CSV projection. A missing authored post can also serve as a target for released actions. The absence of its identifier from the CSV prevents a tight bound on the number of lost target joins or on changes to the matched-post sample. In the target-join audit, report the denominator and loss rate for each layer of the released archive.

For RQ1, report each layer's observed counts and recompute the contrast after excluding the accounts with known omissions from all three layers together. This measures sensitivity to the observed contribution of affected accounts. It does not recover the unobserved edges. Once topic, cohort and labels are frozen, report an additional identification interval for a layer as `C/(M+B)` to `(C+B)/(M+B)`, where `C` is the observed crossing count, `M` is the observed eligible count and `B` is a defensible ceiling on added eligible events or ordered pairs in that layer. State the fixed-cohort assumption. Where Pass 2 is available, intersect CSV endpoint roles with the observed topical activity as a **conditional** check, since a user without observed evidence may hold evidence in the missing archive records.

For S1, assess only the recorded reply and quote times. Compare weekly coverage, with a boundary on 7 October 2023, and rerun the time series on accounts whose archive coverage does not show a discrepancy. Selection into observed text and shifts in platform composition still limit interpretation.

**Suggested methods sentence.** “The v3 post archive lacked matching records for 0.849% of occurrences in the publisher’s interaction CSV, and 99.35% of those occurrences came from accounts with no valid post rows in the archive. We restricted the interaction analysis to the released post archive because it supplies the text and target identifiers needed for the study.”
