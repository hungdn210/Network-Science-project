# S2 benchmark on Twitter 2010

Conover et al. sampled political communication around the 2010 U.S. midterm elections on Twitter. The S2 benchmark reproduces the retweet and combined mention/reply layers of the pilot using actor → recipient direction. The primary benchmark uses distinct directed pairs between users with published left/right labels, taking each layer’s released largest weakly connected component. The dyadic contrast uses the shared account index from `all.*`. The temporal hold-out fits early retweet communities in the first 21 days and measures crossing among their members from the cutoff onward. The published and hold-out labels are derived from retweets. [Conover et al. release](https://doi.org/10.5281/zenodo.4589065)

Run the benchmark in the project environment with the release folder at `conover2011/` under `WTAD_DATA_ROOT`. The default data root is `D:/Network_Science_Data`.

```powershell
uv run --locked python scripts/download_conover.py
uv run --locked python scripts/download_conover.py --verify-only
uv run --locked python -m wtad supporting --s2
```

The [aggregate JSON](../results/s2_twitter2010.json) gives both directed mixing matrices, both directional shares by sender side and across all interactions, and the null diagnostics. The [figure](../figures/s2_twitter2010.png) compares the observed shares with the simple fixed-degree pair null, the loop-free fixed-strength event null and the corresponding analytic stub expectations. The [T7 report](task_reports/T7.md) records the reproduced values and dyadic intervals.

For comparison, our calculation from An et al. (2024), Table 1 (p. 73), adds the Democrat → Republican and Republican → Democrat counts and divides by all four partisan cells for direct interactions with original posts. Retweets give (230,614 + 546,706) / 43,186,941 = **1.8%**, quotes give (157,367 + 418,280) / 3,950,943 = **14.6%**, and replies give (237,716 + 477,637) / 2,862,223 = **25.0%**. Both studies use Twitter, a separate platform from the main Bluesky study. An et al. distinguish replies and quotes and label highly active users Democrat or Republican for March–October 2021 COVID-19 and vaccine discussions. Conover pools mentions and replies and uses left/right retweet-community labels for the 2010 midterm period. The comparisons are descriptive. [An et al., Table 1](https://ojs.aaai.org/index.php/ICWSM/article/download/31298/33458/35354#page=4)
