# CP1 · Monday 7 December 2026 · TA check-in

**Question.** How often do Bluesky interactions cross stances by layer and on shared posts, what do cross-side replies and quotes mean, and do bridge accounts recur on held-out links?
**Design.** Compare directed pairs on one labelled cohort against a fixed-degree null. Code reserved authored evidence on an immediate Gaza ceasefire or continued military assistance to Ukraine. Share only aggregates.

**Data freeze.** Failla–Rossetti v3 (Zenodo 14669616), 29 November 2026. Eight files verified against publisher MD5s (21,957,105,933 bytes).
**Reconciliation.** 233,078,977 valid post rows, 2,363,248 timelines, 78 invalid rows, 7 content-collision IDs. Compared 152,728,104 CSV and 151,431,319 qualifying archive rows (1,296,785 CSV-only, 0 archive-only occurrences).

**Join validity.** Overall target resolution (reply 98.76%, quote 98.91%, repost 98.83%). Author mismatches = 0. Repost text hashes matched in 62,158,476 of 62,158,477 comparable pairs.

**Attrition.** I–P = Israel–Palestine, R–U = Russia–Ukraine. Rows count events until the last row, which counts distinct directed pairs. At k = 3, an account has at least three reserved evidence posts.

| Stage | I–P reply | I–P quote | I–P repost | R–U reply | R–U quote | R–U repost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Raw candidates | 82,475,740 | 6,271,925 | 62,905,746 | 82,475,740 | 6,271,925 | 62,905,746 |
| Valid targets | 81,452,160 | 6,203,560 | 62,171,007 | 81,452,160 | 6,203,560 | 62,171,007 |
| After self-edge removal | 71,434,920 | 4,829,807 | 62,171,007 | 71,434,920 | 4,829,807 | 62,171,007 |
| After ID cleanup | 71,315,925 | 4,758,381 | 62,158,478 | 71,315,925 | 4,758,381 | 62,158,478 |
| Usable dates + target English | 40,512,654 | 3,244,492 | 41,521,368 | 40,512,654 | 3,244,492 | 41,521,368 |
| Strict target match | 164,801 | 43,259 | 619,442 | 52,217 | 12,949 | 184,208 |
| After evidence exclusions | 106,983 | 28,412 | 425,659 | 34,411 | 8,461 | 126,146 |
| Both endpoints meet k = 3 | 58,654 | 15,318 | 156,542 | 10,903 | 2,811 | 34,240 |
| Common cohort, k = 3 | 40,319 | 14,325 | 125,909 | 7,254 | 2,560 | 25,500 |
| Distinct directed pairs, k = 3 | 26,779 | 11,724 | 67,375 | 3,907 | 1,850 | 8,789 |

**Same-post feasibility before labelling.** Cells count distinct targets with reply + repost / all three layers. Both means the reactor and target author meet k = 3. Actors only applies k to the reactor. Early excludes the last 14 publication days.

| Topic | Both | Actors only | Both, early | Actors only, early |
| --- | ---: | ---: | ---: | ---: |
| Israel–Palestine | 11,515 / 3,227 | 12,934 / 3,572 | 10,724 / 3,020 | 12,070 / 3,344 |
| Russia–Ukraine | 3,928 / 710 | 4,454 / 801 | 3,629 / 654 | 4,127 / 739 |

**Full-release coverage.** Of 1,296,785 CSV-only occurrences (0.849%), 99.35% came from 16,191 accounts missing from the archive. Loss could be one-sided because their stances are unknown.

**Three-edge example.** A₁ reposts B₁ four times and A₂ once. B₁ reposts B₂ once. Crossing is 1/3 directed pairs or 4/6 events.
**Ambiguous coding example.** Sympathy for Ukrainian civilians without a position on continued military assistance is insufficient stance evidence.

**G1 passed. G2 pending.** Each topic needs independent development-set agreement, grouped out-of-fold precision, predicted common-cohort minority counts and a blinded interval-width projection. The matched-post count on the labelled cohort sets the scope of the same-post comparison.

**Questions for the instructors**

1. Do the stance propositions and any narrowing fit the registered project?
2. Is the Failla v3 dataset acceptable with an empty licence field?
3. Is our handling of political labels sufficient (pseudonymised, aggregates only, no quotations)?
4. Do you approve the API samples (public endpoints, hashed identifiers, deletion path)?
5. Does this check-in count as our first checkpoint, and which session should we use for the second?
6. Russia–Ukraine's pre-labelling cohort is 26% the size of Israel–Palestine's (k = 3: 826 vs 3,177 common-cohort accounts). If the minority side is very small, should we keep it as a replication, narrow it to a two-layer question, or drop it?
