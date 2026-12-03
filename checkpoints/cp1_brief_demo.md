# CP1 · Monday 7 December 2026 · TA check-in · DEMO

**Pass 2 aggregates pending.** The tables below mark unavailable stages.

**DEMO — prefix only.** The coverage audit refers to the full release.

**RQ1.** On the same Bluesky post, do replies connect people with opposing stances more often than reposts do? Quote is the secondary contrast.
**RQ2.** How much of that gap reflects differences in the follow overlap of the pairs each layer reaches, and how much remains when pairs have comparable follow overlap?
**RQ3.** Do the remaining low-overlap cross-stance links concentrate on a few accounts, tested on held-out pairs?

**Design.** Compare directed pairs on one labelled cohort against a fixed-degree null. Code reserved authored evidence on an immediate Gaza ceasefire or continued military assistance to Ukraine. Share only aggregates.

**Two estimands.** Distinct directed pairs explain the pooled gap. The same-post headline uses Kitagawa on pooled reactors after weighting each shared post equally within each layer.
The follow snapshot is undated. The difference in crossing rates at comparable follow overlap is descriptive. Influence, homophily and shared environment can give the same pattern (L11, pp. 20–23).

**Data freeze.** Failla–Rossetti v3 (Zenodo 14669616), 29 November 2026. Eight files verified against publisher MD5s (21,957,105,933 bytes).
**Reconciliation.** 230,328 valid post rows, 2,000 timelines, 0 invalid rows, 0 content-collision IDs. Compared 146,377 CSV and 146,377 qualifying archive rows (0 CSV-only, 0 archive-only occurrences).

**Join validity.** **PENDING**

**Attrition.** I–P = Israel–Palestine, R–U = Russia–Ukraine. Rows count events until the last row, which counts distinct directed pairs. At k = 3, an account has at least three reserved evidence posts.

| Stage | I–P reply | I–P quote | I–P repost | R–U reply | R–U quote | R–U repost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Raw candidates | 75,168 | 7,259 | 64,378 | 75,168 | 7,259 | 64,378 |
| Valid targets | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** |
| After self-edge removal | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** |
| After ID cleanup | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** |
| Usable dates + target English | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** |
| Strict target match | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** |
| After evidence exclusions | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** |
| Both endpoints meet k = 3 | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** |
| Common cohort, k = 3 | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** |
| Distinct directed pairs, k = 3 | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** | **PENDING** |

**Same-post feasibility before labelling.** Cells count distinct targets with reply + repost / all three layers. Both means the reactor and target author meet k = 3. Actors only applies k to the reactor. Early excludes the last 14 publication days.

| Topic | Both | Actors only | Both, early | Actors only, early |
| --- | ---: | ---: | ---: | ---: |
| Israel–Palestine | **PENDING** | **PENDING** | **PENDING** | **PENDING** |
| Russia–Ukraine | **PENDING** | **PENDING** | **PENDING** | **PENDING** |

**Full-release coverage.** Of 1,296,785 CSV-only occurrences (0.849%), 99.35% came from 16,191 accounts missing from the archive. Loss could be one-sided because their stances are unknown.

**Three-edge example.** A₁ reposts B₁ four times and A₂ once. B₁ reposts B₂ once. Crossing is 1/3 directed pairs or 4/6 events.
**Ambiguous coding example.** Sympathy for Ukrainian civilians without a position on continued military assistance is insufficient stance evidence.

**G1 passed. G2 pending.** Each topic needs independent development-set agreement, grouped out-of-fold precision, predicted common-cohort minority counts and a blinded interval-width projection. The matched-post count on the labelled cohort sets the scope of the same-post comparison.

**Blinded coverage.** Common-cohort counts **PENDING**.
If both topics pass G2, Israel–Palestine is primary and Russia–Ukraine is a replication. If one passes, run design C on that topic. If neither passes, follow-only becomes primary and uses same-post overlap contrasts and held-out low-overlap bridges.

**Feedback and logistics**

- Feedback on the two estimands, follow-overlap measurement, and how we present the limitations.
- Archive licence clarification, privacy safeguards and checkpoint logistics.
