# Guide to the result files

Every result in the report comes from a JSON file in `results/`. This guide says which command writes each
file and where its main numbers sit. A number in the report carries a tag of the form
`{{res:FILE.PATH|DIGITS}}`, for example `{{res:follow_only_israel_palestine.rq1.primary.estimate|2}}`;
[report/final/README.md](../report/final/README.md) explains how `check-report` reads the tags. Most files
exist once per topic, with the suffix `_israel_palestine` or `_russia_ukraine` (written `_TOPIC` below).

Common fields:

- `estimate` is a gap in percentile points of the embeddedness score unless `units` says otherwise.
- `author_bootstrap_pp.interval95.0` and `.1` are the bounds of the 95% interval from resampling post authors.
- `posts` and `authors` give the support of a same-post comparison.
- `null_mean`, `null_interval_95` and `tail_probability` summarise 1,000 random follow networks with the
  same degrees. `observed_gap` is the real gap on the scale of those networks, which rank cohort pairs only.
- `generation` records the command, the Git revision, and the hashes of the code, configuration and inputs.
  `results/MANIFEST.json` lists every file with its command and SHA-256.

## RQ1 on the archive

| File | Command | Main paths |
| --- | --- | --- |
| `follow_only_TOPIC.json` | `wtad follow-only --topic TOPIC` | `rq1.primary` (reply minus repost on the same post, the primary test); `rq1.secondary.quote_minus_repost`, `rq1.secondary.reply_minus_quote`, `rq1.secondary.far_share_difference`; `rq1.tier_b` (no direct follow link); `rq1.robustness.all_retained`, `.snapshot_window` (last 61 days), `.exclusive_reactors`, `.alternative_far_shares`; `rq1.direct_links.LAYER.either`; `common_cohort_accounts` |
| `follow_null_TOPIC.json` | `wtad follow-null --topic TOPIC` | `observed_gap`, `null_mean`, `null_interval_95`, `tail_probability`, `rhat`, `ess`, `validated`, `configuration.seed` |
| `follow_exploratory_TOPIC.json` | `wtad follow-exploratory --topic TOPIC` | `rq1.equal_reactor_weights` (pooled gap), `rq1.by_scored_reposters.N` (posts grouped by number of reposters), `rq1.post_fixed_effect`, `rq1_quote_minus_repost`, `rq1_three_reactions` |
| `follow_null_exploratory_TOPIC.json` | `wtad follow-null-exploratory --topic TOPIC` | `contrasts.tier_a`, `.quote_minus_repost`, `.reply_minus_quote`, `.tier_b`, each with `observed_gap`, `null_mean`, `null_interval_95`, `tail_probability` |
| `follow_null_exploratory_all_TOPIC.json` | `wtad follow-null-exploratory --topic TOPIC --population all` | `contrasts.CONTRAST.primary_reference` (the all-accounts estimate and interval) and the null fields of each contrast; `rows` |
| `plain_overlap.json` | `python scripts/rq1_plain_overlap.py --topic all --output results/plain_overlap.json` | `topics.TOPIC.contrasts.CONTRAST.jaccard` and `.length_adjusted_jaccard` (plain Jaccard overlap, in percentage points) |
| `period_split_TOPIC.json` | `wtad period-split --topic TOPIC` | `cohort.reply_minus_repost.before`, `.after`, `.difference` (around 6 February 2024) |
| `proximity_feasibility_TOPIC.json` | `wtad proximity --topic TOPIC` | `follow_index_edges` and the pair counts of each population |

## Conflict posts against ordinary posts (exploratory)

| File | Command | Main paths |
| --- | --- | --- |
| `comparison_TOPIC.json` | `wtad comparison --topic TOPIC` | `all_accounts.paired`, `.eligible_topic_posts`, `.unpaired`; `all_accounts.contrasts.CONTRAST.topic`, `.other_posts`, `.difference`, `.pairs_of_posts`, `.layer_means`; the same under `same_authors` |
| `comparison_null_TOPIC.json` | `wtad comparison-null --topic TOPIC` | `all_accounts.contrasts.CONTRAST.topic`, `.other_posts` and `.difference`, each with the null fields |

## Network description, communities and RQ2

| File | Command | Main paths |
| --- | --- | --- |
| `network_description_TOPIC.json` | `wtad network-description --topic TOPIC` | `layers.LAYER.reciprocity`, `.directed_pairs`, `.events`, `.active_accounts`, `.in_degree`, `.out_degree`, `.largest_weak_component_share`; `common_cohort_accounts` |
| `topic_overlap.json` | `wtad topic-overlap` | `intersection.accounts`, `.authors`, `.posts`, `.directed_pairs` (shared by the two topics) |
| `follow_communities_TOPIC.json` | `wtad follow-communities --topic TOPIC --communities FILE --runs FILE` (private partition files) | `partition.modularity`, `.communities`, `.community_sizes_at_least_10`, `.follow_links`, `.adjusted_rand_index`, `.run_modularities`; `pairs.LAYER.crossing_share` and `pairs.LAYER.null`; `same_post.reply_minus_repost`, `same_post.quote_minus_repost` (in percentage points); `by_run.runs` (all ten runs) |
| `follow_only_TOPIC.json` | see above | `rq2.low_overlap_bridges.fold_orders.N.removal_curve.K` with `removed_percent`, `removed_count`, `targeted_retained_share`, `high_degree_retained_share`, `matched_random`; `rq2.low_overlap_bridges.fold_orders.N.original_low_overlap_links`; `rq2.concentration` |
| `follow_bridge_matched_TOPIC.json` | `wtad follow-bridge-matched --topic TOPIC` | `null.observed_gap`, `null.null_mean` (bridging gap within degree bins against random networks) |

The share of distant links removed is one minus a retained share. For example, 41% in the abstract is one
minus `targeted_retained_share` at `removed_percent` 1 in fold order 0 (0.5924).

## Our own sample of December 2026

| File | Command | Main paths |
| --- | --- | --- |
| `live_2026_TOPIC.json` | `wtad live-analysis --topic TOPIC` (private database) | `decision` (the reading fixed in advance); `estimates.CONTRAST` and `null.contrasts.CONTRAST` for `quote_minus_repost`, `reply_minus_quote`, `reply_minus_repost` and their `cohort_` versions; `counts`; `rules`; `window` |
| `live_2026_exploratory_TOPIC.json` | `wtad live-exploratory --topic TOPIC` | `plain_overlap.jaccard.CONTRAST`, `plain_overlap.residual.CONTRAST`; `partition`; `crossing.pairs.all_accounts`, `crossing.same_post.reply_minus_repost`; `yardstick.N` (archive weeks used as a yardstick) |
| `live_2026_gap_fill.json` | `python scripts/live_gap_record.py` | `hours.gap`, `posts_by_topic.TOPIC.from_relay`, `posts_in_gap` (the 7.3-hour stream gap of 17 December, filled from the relay) |

## Data and filters

| File | Command | Main paths |
| --- | --- | --- |
| `pass1_summary.json` | `wtad pass1-reconcile` | `posts.rows`, `posts.distinct_users`, `posts.lang_eng_rows`, `interactions.csv_rows`, `invalid_rows` |
| `attrition_v0_TOPIC.json` | `wtad pass2` | `stages_1_to_6.STAGE.LAYER.events` (from `raw_candidates` to `topic_match`), `after_evidence_exclusion` |
| `deciding_number_v0.json`, `pass2_diagnostics_v0.json` | `wtad pass2` | Population checks and the sizes of the private outputs |

## Older files, carried over unchanged

These files come from the stance design, synthetic checks and the Twitter benchmark. The rebuild does not
write them again ([rebuild_carried_over.txt](rebuild_carried_over.txt)); `MANIFEST.json` gives their commands.

| File | What it holds |
| --- | --- |
| `g2_TOPIC.json` | The label-agreement gate of the first design (`criteria.development_reliability`: 60 paired accounts, threshold 0.6, failed in both topics) |
| `s2_twitter2010.json` | The Conover et al. benchmark: `mention_minus_retweet.events.effect_pp` |
| `release_gap.json`, `report_data_provenance.json` | Checks of the archive release |
| `dry_run_TOPIC.json`, `pass1_summary_prefix.json` | Early test runs |
| `*_synthetic.json`, `kappa_validation_synthetic.json` | Checks of the methods on invented data |
