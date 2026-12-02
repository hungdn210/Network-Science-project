# CP1 · Monday 7 December 2026 · TA check-in · DEMO

**DEMO — prefix only.** The coverage audit refers to the full release.

**Question.** How often do Bluesky interactions cross stance lines by layer and on the same post, what do cross-side replies and quotes mean, and do bridge accounts recur on held-out links?
**Design.** Compare directed pairs on one labelled cohort against a fixed-degree null. Code stance from reserved authored evidence on an immediate Gaza ceasefire or continued military assistance to Ukraine. Keep political labels private and show only aggregates.

**Data freeze.** Failla–Rossetti v3 (Zenodo 14669616), 29 November 2026. All eight files verified against publisher MD5s (21,957,105,933 bytes).
**Reconciliation.** 230,328 valid posts, 2,000 timelines, 0 invalid rows, 0 content-collision IDs. Within the reconciliation scope, 146,377 CSV rows and 146,377 qualifying archive rows. The projection found 0 CSV-only and 0 archive-only occurrences.

**Attrition.** I–P = Israel–Palestine, R–U = Russia–Ukraine. Counts are events through the penultimate row. Evidence eligibility is a proxy for stance labels.

| Stage | I–P reply | I–P quote | I–P repost | R–U reply | R–U quote | R–U repost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Raw candidates | 75,168 | 7,259 | 64,378 | 75,168 | 7,259 | 64,378 |
| Valid targets | 10,936 | 1,560 | 29 | 10,936 | 1,560 | 29 |
| After self-edge removal | 57 | 6 | 29 | 57 | 6 | 29 |
| After ID cleanup | 57 | 6 | 29 | 57 | 6 | 29 |
| Usable dates + target English | 48 | 4 | 26 | 48 | 4 | 26 |
| Strict target match | 0 | 0 | 0 | 0 | 0 | 0 |
| After evidence exclusions | 0 | 0 | 0 | 0 | 0 | 0 |
| Both endpoints meet k = 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| Common cohort, k = 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| Distinct directed pairs, k = 3 | 0 | 0 | 0 | 0 | 0 | 0 |

**Deciding number, k = 3.** Distinct targets with reply + repost / all three layers, by evidence definition.

| Topic | Both endpoints | Reacting accounts only |
| --- | ---: | ---: |
| Israel–Palestine | 0 / 0 | 0 / 0 |
| Russia–Ukraine | 0 / 0 | 0 / 0 |

**Full-release population coverage.** Of the 1,296,785 CSV occurrences absent from the post archive (0.849%), 99.35% came from 16,191 accounts absent from the post archive. The stance of absent accounts cannot be measured, so one-sided loss cannot be excluded.

**Three-edge example.** One A account reposts a B account four times and another A account once. The B account reposts another B account once. Crossing is 1/3 directed pairs or 4/6 events.
**Ambiguous coding example.** A person expresses sympathy for Ukrainian civilians and gives no position on continued military assistance. Code the stance evidence as insufficient.

**G1 passed. G2 pending.** Both topics need independent agreement on the development subset, predicted minority counts in the common cohort, labelled matched-post counts and a blinded projection of primary interval width.

**Questions for the instructors**

1. Do the stance propositions and any narrowing fit the registered project?
2. Is the Failla v3 dataset acceptable with an empty licence field?
3. Is our handling of political labels sufficient (pseudonymised, aggregates only, no quotations)?
4. Do you approve the API samples (public endpoints, hashed identifiers, deletion path)?
5. Does this check-in count as our first checkpoint, and which session should we use for the second?
