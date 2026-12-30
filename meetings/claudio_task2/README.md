# Claudio: what is still needed

*Who Talks Across the Divide?* · updated 30 December 2026

## All your tasks at a glance

These are the six tasks of 10 December, with what is done and what is left.

| # | Task | Status | Due |
|---|---|---|---|
| 1 | Communities in the follow network | Done (12 December), thank you | — |
| 2 | Boundary crossing and bridging accounts | **Open: steps 1 to 3** (step 4 is done) | **Sun 3 Jan** |
| 3 | Your report sections | Done, on branch `claudioo2-report` | — |
| 4 | One clean reference list for the whole report | **Open** | **Sun 3 Jan** |
| 5 | Read Nicola's sections and comment | **Open** | **Sun 3 Jan** |
| 6 | Slides and speaking: communities and bridges (11:30 to 18:30 of the video, about 7 minutes) | **Open** | slides Mon 4 Jan, rehearsals 5 and 7 Jan, recording 8 Jan |

**Task 4.** Make sure that every citation in `report/final/*.md`, including Nicola's and your sections, has exactly one entry in `report/references.bib`, and that every entry is checked in `report/references_verification.md`. List the entries that no section cites, so that we can decide together whether to drop them.

**Task 5.** Nicola's sections are on branch `nicola-sections` (`data_networks.md`, `results_networks.md`, `limitations_ethics.md`). Please read them and send your comments, especially where they touch communities and crossing.

**Task 6.** Phi Hung Nguyen sends you a draft deck with a frame for each of your slides (marked DRAFT, numbers and figures from our results). Your slides and what you say on them are yours to write.

The rest of this page is about Task 2.

## Task 2: why it matters

Thanks for your report sections, they read well. Your explanation of the removal test (step 4 below) is done. What is still missing are the computations of steps 1 to 3. Our existing results do not contain the centrality checks, so the report currently says "We did not complete these checks" (`report/final/methods_communities.md`, last paragraph). Only your part can fill this gap. It should take about 3 to 5 hours.

## Your data

The data is in this folder: `CLAUDIO_task2_package_2026-12-12.zip`. Unzip it outside the repository, so that the CSV files are not committed again. It holds the same data files as the package of 12 December; only the old task sheet is left out, because this page replaces it.

The zip contains:

| File | What it is |
|---|---|
| `reactions_israel_palestine.csv`, `reactions_russia_ukraine.csv` | One row per pair of accounts and layer: `layer` (reply, repost, quote), `source`, `target`, `count`, `overlap` (`low` = the two accounts share few follows for their size, `high` = many, empty = no score), `fold` (1 or 2, the random half of the pair) |
| `accounts_*.csv` | All accounts of the topic |
| `removal_curves_*.csv`, `.png`, `.pdf` | Results of the removal test (step 4) |

The account numbers are the same as in your follow and community files from Task 1. Check that you read the data correctly:

| Topic | Reply rows | Repost rows | Quote rows | `low` rows | Links in half 1 | Links in half 2 |
|---|---:|---:|---:|---:|---:|---:|
| Israel–Palestine | 37,307 | 116,146 | 18,596 | 82,960 | 74,190 | 74,646 |
| Russia–Ukraine | 7,483 | 19,564 | 4,089 | 14,874 | 12,485 | 12,692 |

## What to do, in order of priority

### Must have: step 2, centralities (Lectures 3 and 7)

Do this twice, once for half 1 and once for half 2.

1. **Training graph.** Take all rows with `fold` = *k*, from all three layers. Build an undirected graph without repeated links. Add all accounts from `accounts_*.csv`, also those without links.
2. **Bridging score** of an account: the number of *different* accounts it shares a `low` row with in that half (in either direction, in any layer).
3. On the training graph compute the **degree** and the **betweenness** (`nx.betweenness_centrality(G)`, exact, normalised as by default). It takes about 6 to 10 minutes per half for Israel–Palestine and under a minute for Russia–Ukraine.
4. **PageRank**: build the same rows as a *directed* graph (arrow from `source` to `target`, all accounts) and use `nx.pagerank(D)` with the default alpha 0.85.
5. **Spearman correlation** (`scipy.stats.spearmanr`) of the bridging score with degree, betweenness and PageRank. Use the accounts with at least one link in that half.
6. **One figure**: bridging score against degree for half 1, both axes on a log scale (add 1 to both).

### Must have: step 3, concentration (Lecture 3)

1. Use all `low` rows (both halves, all layers, each row once). For each account, count its `low` rows as `source`, as `target`, and both together.
2. What share of all `low` rows do the top 1% and top 10% of accounts hold? Count all accounts, also those with 0, and round the number of top accounts up: 73 and 723 for Israel–Palestine, 26 and 256 for Russia–Ukraine. For "both together", the total is twice the number of `low` rows.
3. The **Gini coefficient** of the same counts, over all accounts: the sum of |*x*ᵢ − *x*ⱼ| over all pairs (*i*, *j*), divided by 2 × *n* × the sum of all *x*.
4. **Freeman centralisation** of betweenness, for each half: the sum over all accounts of (largest betweenness − betweenness of the account), divided by (number of accounts − 1). Use the normalised betweenness of step 2.

### Should have: step 1, crossing (Lecture 5)

This is an independent check of the crossing numbers in your results section.

1. Use your community file (run 6, the run with the highest *Q*). For each layer, the **crossing share** is the share of rows whose two accounts are in different communities. It should equal the observed shares in Table 4 of `report/final/results_communities_rq2.md`.
2. Compare it with **100 random networks** per layer that keep every account's number of outgoing and incoming links. Use the function below with seeds 1 to 100 and `nswap` = 10 × the number of rows. It takes a few seconds per network.
3. Report the observed share, and the mean and the 2.5% and 97.5% percentiles of the 100 random shares.

```python
import random

def directed_swaps(pairs, nswap, seed):
    """Swap a->b, c->d into a->d, c->b. Keeps in- and out-degrees, no self-links, no repeats."""
    rng = random.Random(seed)
    edges = list(pairs)            # list of (source, target) of one layer
    present = set(edges)
    done = tries = 0
    while done < nswap:
        tries += 1
        if tries > 100 * nswap:
            raise RuntimeError("too many tries")
        i, j = rng.randrange(len(edges)), rng.randrange(len(edges))
        (a, b), (c, d) = edges[i], edges[j]
        if a == d or c == b or (a, d) in present or (c, b) in present:
            continue
        present -= {(a, b), (c, d)}
        present |= {(a, d), (c, b)}
        edges[i], edges[j] = (a, d), (c, b)
        done += 1
    return edges
```

## What to send back by Sunday 3 January

Push to a new branch `claudio-task2`, in a folder `scripts/claudio/`, as Nicola did with `nicola-extra`:

- your notebook or script, so that the rebuild can repeat the numbers;
- one CSV with the crossing results (step 1) and one CSV with the results of steps 2 and 3, **totals only**;
- the figure of step 2.

Do not push the unzipped CSV files or other files with account numbers. Clear notebook outputs that print account numbers before you push.

Then replace the last sentence of `report/final/methods_communities.md` with what you did, and add the results to `report/final/results_communities_rq2.md`. Phi Hung Nguyen puts your totals into a results file so that the numbers can carry tags.

If something is unclear, write to Phi Hung Nguyen early.
