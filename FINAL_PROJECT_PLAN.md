# Who Talks Across the Divide? — Final project plan

Network Science HS26 · Group final project (60% of the grade) · Three members · Work plan updated 1 December 2026 · Submission Monday 11 January 2027

This plan combines the research design and project schedule drafted on 29 November. Record later changes in section 12 with a date and a reason.

Phi Hung Nguyen leads the three work streams covering data, stance and meaning, and network comparisons. Section 4.1 assigns independent coding, checks and presentation roles to the teammates. Section 0 gives the next actions and questions for review.

**Sources.** The assessment requirements come from the organisation slides in Session 01 and the project brief in Session 05 (slides 11–29), available in the course materials. The research design draws on L01–L11, the data audit and the pilot results. Phi Hung Nguyen still needs to confirm the registration, template and checkpoint record on OLAT.

---

## 0. Work remaining on 1 December 2026

Start with the human coding and checkpoint scheduling while technical work proceeds in parallel. Phi Hung Nguyen owns the analysis decisions. Paths below are relative to this repository. Each coder works with sheets shared privately by Phi Hung Nguyen. The coding keys and completed returns live in private storage.

### Verified starting point

All eight Failla v3 files matched the publisher checksums. The full Pass 1 accepted 233,078,977 post rows. The full Pass 2 resolved 98.76% of reply targets, 98.91% of quote targets and 98.83% of repost targets, with zero author mismatches. Repost text hashes agreed for 62,158,476 of 62,158,477 comparable pairs. The release-coverage audit found 1,296,785 CSV-only rows. Accounts absent from the released posts account for 99.35% of this gap, and their stances are unknown. The aggregate results are in `results/pass2_diagnostics_v0.json` and `results/release_gap.json`. [Download and checksum instructions](README.md#data-access)

These pre-labelling counts cover distinct targets receiving both a reply and a repost. The published proxy requires at least three reserved evidence posts at each endpoint. The blinded G2 receipt will give the matched-target count on the rebuilt cohort.

| Eligible target posts | Israel–Palestine | Russia–Ukraine |
|---|---:|---:|
| Actor and target author meet the evidence threshold | 11,515 | 3,928 |
| Both have eligible A/B labels in the rebuilt common cohort (G2) | Pending | Pending |

The pre-labelling common cohorts contain 3,177 and 826 accounts, respectively, from `results/deciding_number_v0.json`.

G1 has implementation-level sampler evidence. G2, G3 and G4 are open. T18 regenerated the CP1 brief and checked four report drafts against the refreshed aggregate manifest. The drafts have 24 result placeholders.

### People and deadlines

- [ ] **Phi Hung Nguyen, before CP1.** Confirm the time and meeting point with Shengliang Zhu for the formal check-in agreed by email for Monday 7 December. Confirm registered scope, template, example papers, upload format and time, AI disclosure rules, prior attendance and eligible Q&A sessions on OLAT. Arrange CP2 (target 10 Dec, fallback 14 Dec). Confirm who will code stance, who will code RQ2, and who will rebuild the project independently. Track the licence enquiry and the two optional data enquiries in section 3.3.
- [ ] **Both stance coders, internal target Wed 2 Dec.** Independently label 20 statements per topic with `docs/codebook_v0.md`. Save as `harry.completed.csv` and `teammate.completed.csv` beside private templates. Run `stance-eval --stage pilot` per topic before discussion. Resolve codebook issues before bulk development coding. Bring available pilot evidence, an invented ambiguous example and the aggregate brief to CP1 on 7 Dec.
- [ ] **Phi Hung Nguyen, recommended reduced schedule.** By 6 Dec review 100 topicality rows, the six diagnostic hand traces and the repost mismatch. Finish both 400-row returns and all 66 traces by 12 Dec. This moves 700 topicality rows and 60 routine traces past G2. Preserve the full audit and matching keys.
- [ ] **Phi Hung Nguyen, by 6 Dec.** Resolve the seven decision questions in `analysis_plan.md` and record the approved design and conditional G2 rules. Confirm the codebook and allocation before development coding. Record learned numeric cutoffs and the blinded topic verdict on their actual dates. Set up private version history separately.
- [ ] **Both stance coders, by 7 Dec.** Complete the independent returns for the same 60 development users per topic. Phi Hung Nguyen additionally codes up to 40 users per topic. Archive originals with `stance-eval --stage dev`. If needed, Phi Hung Nguyen can predeclare one registered topic before coding and apply the same thresholds.
- [ ] **Phi Hung Nguyen and analyst, Tue 8 Dec.** Fit the development classifiers. Phi Hung Nguyen approves the proposed numeric cutoffs. Run `stance-predict`, `g2-feasibility` and `gate-g2` per candidate. Record the dated blinded decision before running outcome commands.

### Technical work that can start before labels arrive

Phi Hung Nguyen owns these work packages and can assign their implementation to Codex. Claude can review the changes against the acceptance checks below.

| Priority and owner | Action and acceptance check |
|---|---|
| Before pilot and development coding · Phi Hung Nguyen and analyst | Restore private-file read access. T18 could enumerate the CSVs and Parquet and read JSON manifests. Opening the CSVs and Parquet returned access denied. Copy each original pilot sheet and its key through authorized access into a separate writable `WTAD_CODING_ROOT`. |
| Before G2 · analyst | Generate both samples using `stance-sheets --stage dev` as soon as the archive and pilot keys are readable. Fixture verification covered the 60/40 split and separately shuffled blind copies. |
| Before report validation · analyst | The refreshed aggregate manifest links each full Pass 2 JSON to the original full-run manifest and generating command. |
| Before G3/G4 · analyst | Run approved real `core` for G3. Use `rq1 --real`, `rq2-sheets`, `rq2-eval`, `rq3 --real`, `figures` and `all` as documented. Verify production runs after the blinded decision. |

**After G2.** Phi Hung Nguyen leads the real analyses. At CP2, record feedback on the selected scope, cohort losses and first estimates. By G3 (13 Dec), reproduce the real primary contrast and its dyadic 95% interval from `make core`. By G4 (20 Dec), finish independent held-out stance validation, RQ2 coding, RQ3, the prespecified sensitivity checks and the supported core exhibits. Apply the cut rules in section 5 if a gate fails. Carry the release-coverage limitation into RQ1 and, if run, S1. Use sections 8–10 and 13 for the report, individual contributions, rebuild by a teammate, recording, slides and upload receipts.

**T18 review.** See `docs/audit_T18.md`, `docs/task_reports/T18.md` and `checkpoints/PHI_HUNG_NGUYEN_TODO_1-8_DEC.md`.

---

## 1. What the course requires, how we meet it, and how we check it

In the owner column, **A, B and C are work streams** (data, stance and meaning, network comparisons), all led by Phi Hung Nguyen since 29 November. Rows marked "All" need every member: the video, the checkpoints and the authorship statement.

| # | Requirement (source) | How we meet it | Acceptance check | Owner | Due |
|---|---|---|---|---|---|
| R1 | Full research cycle on a real system or a specific model (brief s20; Org s43) | Defined population → validated stance → directed graphs → comparisons against rival explanations → interpretation | Trace one finding from a source row through a graph and an estimate to a sentence in the conclusion | All | 11 Jan |
| R2 | "Involved and innovative" (brief s21; Org s44 "very involved") | Three questions a reader can follow (section 3.1); narrow contribution statements | The report states what is new relative to named prior work | C | 3 Jan |
| R3 | Team work and each contribution clear (brief s22; Org s45) | One lead per work package; commit history; `CONTRIBUTIONS.md` | Each member can explain one decision they made, one result they checked and one limitation | All | 11 Jan |
| R4 | Collecting data yourselves strongly encouraged (brief s23) | Original human-coded stance and conversation samples, plus the documented random-baseline API pilot. A two-sided seed sample is optional after instructor approval. | Protocols for sampling, retrieval and annotation identify the source of each result | A, B | 13 Dec |
| R5 | Advanced analysis strongly encouraged (brief s24) | Validated directed null models; same-post comparison; held-out bridge test; dependence-aware inference | Sampler passes exact tests; inference verified on synthetic networks | C | 20 Dec |
| R6 | A published network may be studied again (brief s25) | Failla & Rossetti (2024) Bluesky archive; Conover et al. (2011) Twitter networks as benchmark | Both cited with DOI and version | A | 13 Dec |
| R7 | Report 7,000–8,500 words or 12–15 pages; OLAT template (brief s16) | Word budget in section 8 | Exported file checked against the template's counting convention | C | 10 Jan |
| R8 | Authorship statement at the end (brief s16–17) | Written from `CONTRIBUTIONS.md` | Statement is the last part of the report and matches the commit history | All | 10 Jan |
| R9 | All analysis code and results (brief s18) | Repository with one documented entry point | Archive builds from a clean clone | A | 10 Jan |
| R10 | Complete data or clear access instructions (brief s18) | Download script with checksums; derived data and annotations in the private submission | A marker can obtain every input needed for the full run | A | 10 Jan |
| R11 | Full reproducibility; every script runs without errors (brief s18) | `make all` with the approved RQ2 allocation; pinned environment; synthetic fixture | A teammate rebuilds each reported number using the documented inputs and logs discrepancies | B | 3 Jan |
| R12 | 20-minute recording on goals, methods and findings (brief s19) | Scripted talk (section 9) | Duration 19:30–20:30 | All | 9 Jan |
| R13 | Follow the slides; every member presents; contributions clear (brief s19) | Each member presents their own work package | Each segment shows the presenter's own figures | All | 9 Jan |
| R14 | Audio and picture good enough to grade (brief s19) | Recording checklist | Video played end to end on another machine | B | 9 Jan |
| R15 | Video and slides submitted by the deadline (brief s19) | Internal upload target 10 Jan; official deadline Monday 11 Jan 2027 | Receipts saved; slide order matches the video | C | 10 Jan internal |
| R16 | At least two instructor checkpoints in Q&A sessions within the final five weeks (brief s27; Org s49) | CP1 agreed with Shengliang Zhu for 7 Dec, time and meeting point pending. CP2 target 10 Dec, fallback 14 Dec. | Notes record date, attendees, material shown, feedback and resulting decisions. A booking alone is not evidence. | All | 14 Dec |
| R17 | At checkpoints: clear objectives, appropriate methods, understanding, answerable questions (brief s28) | One-page brief per checkpoint (section 10) | Every member explains a part they did not build | All | each CP |
| R18 | A missed checkpoint or weak grasp can lower the grade or fail (brief s29) | Weekly teach-back | Teach-back notes in `meetings/` | All | weekly |
| R19 | Each member graded on own contribution (brief s12) | Balanced hour budget (section 4.2) | Contribution table agrees with the work done | All | 11 Jan |
| R20 | The project must be passed (brief s13) | Minimum viable result locked by gate G3 | `make core` rebuilds the core result | All | 13 Dec |

---

## 2. Quality bar

1. **A grader can trace every conclusion** back to its denominator, data, code and assumptions, even when the result contradicts the original expectation.
2. **Plan frozen before outcomes are seen.** Stance propositions, cohort rules, estimands, primary contrast, smallest effect of interest and topic rule are committed to Git and tagged `plan-v1` before any mixing rate is computed.
3. **Validated measurement.** Double-coded held-out stance labels with per-side precision and recall; a tested topic dictionary; a traced target-post join.
4. **Validated randomisation.** Samplers pass exact small-graph tests before any null interval is reported. Observed statistics and their nulls use the same counting unit.
5. **Honest inference.** Effect sizes in percentage points with intervals that respect shared senders and recipients. Holm adjustment for the contrast family. p-values read as in L04.
6. **Rival explanations tested, not assumed away.** Activity imbalance (degree-preserving null), post selection (same-post comparison), a few dominant accounts (held-out bridge test), label error (sensitivity).
7. **No causal over-claiming.** We measure interaction mixing. Exposure, persuasion and opinion change are unobserved (L11: influence, homophily and shared environment leave the same trace).
8. **Every result is reportable.** A small difference, a reversal, or a well-measured absence of cross-side reposts each answers the question.
9. **Reproducible by someone else.** Clean-machine rebuild by a member who did not write the code.
10. **Ethical handling.** Political stance is sensitive. Pseudonymised identifiers, no quoted posts, aggregates only, private storage, a deletion path for collected data.

---

## 3. Research design

### 3.1 Question and research questions

**Main question.** Among accounts with independently documented positions on the same political question, how often do Bluesky users interact across those positions through reposts, replies and quotes; does the difference survive comparison on the same posts; and what are people saying in the cross-side exchanges?

| RQ | Question | Primary evidence | Status |
|---|---|---|---|
| RQ1 | When reacting to posts, do users cross the stance boundary more through replies, quotes or reposts — overall, against a degree-preserving null, and **within the same target post**? | Directed mixing per layer; null comparison; same-post differences | **Core** |
| RQ2 | When people read these cross-side replies and quotes, are they agreement, disagreement, information-seeking or unclear? | Double-coded conversation sample | **Core** |
| RQ3 | Do the accounts that connect the two sides keep doing so on relations not used to identify them? | Held-out bridge test with matched controls | **Core** |
| S1 | How did authored reply/quote mixing of a fixed panel change around 7 October 2023? | Weekly descriptive series with placebo dates | Supporting |
| S2 | How do the Bluesky layer contrasts compare with Twitter benchmarks? | Conover et al. 2011 (replicated); An et al. 2024 (published counts) | Supporting |
| X | One mechanism or simulation | Section 3.10 | Optional, gate G4 |

The proposed primary contrast is the reply minus repost cross-side share on directed actor–target pairs in the common cohort. The secondary contrasts are quote minus repost and reply minus quote. Phi Hung Nguyen will confirm the proposed smallest difference of interest of 5 percentage points at the `plan-v1` freeze.

**If matched posts are scarce:** the same-post estimate is reported for the eligible subset only, and the three-layer comparison plus the bridge test become the main axis.

### 3.2 Contributions, stated narrowly

1. A three-layer comparison (reposts, replies, quotes) on one labelled cohort, with every layer defined from the same target posts and compared with a validated directed null.
2. A same-post comparison that separates what kind of post attracts a reaction from how people react to the same post.
3. Stance labels tied to a named proposition and validated by independent coders, instead of detected communities. Olszewski (2026) found that political topics in this archive did not score above non-political controls on structural controversy.
4. A held-out test of whether "bridge" accounts are a stable role or an artefact of how they were selected.
5. A data-construction finding: 47.7% of archive rows with a quoted-author field (5,764,325 of 12,085,583) are reposts of someone else's quote. Counting that field directly inflates authored quotes.

**Positioning.** Cite and distinguish: Conover et al. 2011; Cinelli et al. 2021; Quelle & Bovet 2025; Salloum et al. 2025; Nogara et al. 2025; Li & Chen 2026 (ICWSM, reply networks on Bluesky); Olszewski 2026; An et al. 2024; Zade et al. 2024; Garimella et al. 2018; Salloum, Chen & Kivelä 2022. We do not claim that quote networks, polarisation or cross-platform comparison are new research areas.

### 3.3 Data sources

| Source | Role | Facts and constraints | Owner |
|---|---|---|---|
| Failla & Rossetti Bluesky Social Dataset v3, Zenodo 14669616 | Core archive | Posts dated 17 Feb 2023–18 Mar 2024; about 4.1M accounts; 235.6M posts; 19.5 GB compressed post files; minute-level dates; pseudonymised IDs; repost rows carry the original post's time; licence field empty (v1/v2 listed CC-BY-4.0) | A |
| API sample 1: random baseline | Survival and timing of historical reposts in an unselected population | Pilot: 200 accounts drawn (seed 20261129) from the Quelle & Bovet frame of 4,754,059 accounts, one page each: 43 accounts had in-window reposts, 833 records. `createdAt` agrees with the record key (median 0.23 s, p95 1.79 s). | A |
| API sample 2: two-sided seed sample | Political interactions with true repost action times | Accounts reached from a two-sided seed list; size set by pilot yield, not by a course rule. Lecturer approval at CP1 first. | A |
| Conover et al. 2011, Zenodo 4589065 | Historical benchmark | Already replicated: retweets 61,157 events, 48,365 directed pairs, 2.03% crossing events; mentions/replies 9,083 events, 7,258 pairs, 33.82%. Licence notices conflict: do not redistribute. | C |
| An et al. 2024 (Table 1) | Published three-layer Twitter benchmark | Cross-party shares 1.8% retweets, 14.6% quotes, 25.0% replies (our calculation from their counts) | C |
| POLITISKY24 v2, Zenodo 15616911 | External test set if US politics is used | 445 human-labelled users | B |

**Not used:** Jetstream v2 archive (true event log only from 2 October 2026), A Blue Start / ICPSR 300499 (follows only), Balduf snapshot (no text), X hydration ($0.005 per post), Truth Social / Gab / Parler (one-sided), Telegram (one layer). Reasons are in the data report.

**Emails this week:** Failla authors (v3 licence); IU OSoMe (firehose archive from August 2023, bonus only); Li & Chen (restricted dataset, bonus only).

### 3.4 Building the study population

1. **Freeze the input.** Record DOI, retrieval date, bytes, publisher MD5 and local SHA-256 for every file. Stream the per-user post files into compact tables keyed by archive IDs. Keep a file manifest, row counts and a small end-to-end example in the repository.
2. **One topical anchor for every layer.** Run the frozen English topic dictionaries on the **target posts** only. A reply points to its immediate parent, a quote to its quoted post, a repost to its shared post. A candidate link enters if its target post matches the topic and its target ID and author join to the archive. So a reply as short as "Exactly" enters on the same basis as a repost of the same parent. Record join rates.
3. **Construct edges (actor → target author).** Check `repost_from` / `reposted_author` first: a repost row can carry reply and quote fields that belong to the shared post. For authored rows, evaluate reply and quote fields separately; one authored post can do both (flag these and test their exclusion). One record per valid action and layer; remove self-edges; handle missing fields and sentinel IDs explicitly; inspect collisions before fixing the deduplication key.
4. **Publish the attrition table** per topic and layer: raw candidates → valid targets → self-edges removed → duplicates removed → usable date and language → topic match → both endpoints with stance evidence → common-cohort events → unique ordered pairs. Count sources and targets separately. Check a stratified sample of hits, ambiguous keywords and near-misses by hand. Trace at least ten examples per layer by hand, including one inherited reply field.
5. **Keep two clocks apart.** In Failla, repost rows carry the original post's time. The three-layer comparison concerns observed reactions to material published in the archive window. Authored reply and quote dates support the weekly series (S1). Repost action times come only from the API samples, after resolving the source post's own `createdAt` and reporting the retrieval success rate. Until then, the pilot's median gap of about 2.3 hours between repost and subject record keys is a key difference, not a validated repost lag. Check sensitivity to excluding target posts published in the last 14 days of the window, which had less time to collect reactions.

### 3.5 Measuring stance

The pilot asks coders to identify a position on a named policy proposition. The two candidate propositions and the reserve option are listed below.

- Israel–Palestine: support for versus opposition to an immediate ceasefire in Gaza.
- Russia–Ukraine: support for versus opposition to continuing international military assistance to Ukraine.
- US politics (reserve): support for the Democratic versus the Republican side, using news-domain leaning (MBFC, at least five rated links per user) as an alternative label source.

Freeze one proposition per topic with examples of both poles, mixed, neutral and insufficient-evidence cases. Name the groups after the proposition.

**Separate the evidence.** Split each user's own authored posts by a fixed hash of the post ID; reserve about 30% as stance evidence. Exclude evidence posts (and exact text copies) from every evaluated action and target. Label users from their own words only, never from what they repost or quote.

**Validation protocol.**
- Development set: up to 100 users per topic in three activity strata. Both coders independently code the seeded 60-user subset. Phi Hung Nguyen codes the remainder. Fit the development-only TF–IDF model with grouped calibration and nested cutoffs for G2 precision.
- Held-out validation: up to 200 new users for the main topic, stratified by prediction, uncertainty and activity. Exclude pilot and development users from either topic. Retain inclusion probabilities. Additional classifier designs require Phi Hung Nguyen's approval.
- Two coders label independently, blind to scores, network position, the layer being evaluated and each other: Phi Hung Nguyen and one teammate (section 4.1). Disagreements are resolved by discussion only after both labels are saved, and the pre-adjudication labels are kept.
- Report full and collapsed confusion matrices, raw agreement, weighted held-out precision and recall, coverage and the majority baseline. Report κ when each coder has at least 10 assignments per category. Give paired 2,000-draw BCa limits when defined.

### 3.6 Choosing the topic at G2 and validating it afterwards

The topic rule must not look at the outcome. **Cross-side counts, layer differences and their stability are results, not selection criteria.** Apply the same window, joins, language rule, coding procedure, cohort definition and feasibility table to Israel–Palestine and Russia–Ukraine.

The proposed design separates the 8 December blinded decision from independent validation on 14–20 December. Phi Hung Nguyen approves the rules by the 6 December freeze. The pilot checks the propositions and codebook.

| Blinded G2 criterion | Proposed rule |
|---|---|
| Development reliability | At least 60 independently double-coded development users per topic by 7 Dec. Require unweighted pre-adjudication κ ≥ 0.60 on A, B and not-assignable, with at least 10 assignments per category per coder. Report paired BCa 95% limits when defined. A sparse table leaves the criterion unmet. |
| Minority-side precision on development users | Grouped out-of-fold precision ≥ 0.80 and lower 95% Wilson bound ≥ 0.65. Learn the cutoffs within each training fold. Report numerator and denominator against Phi Hung Nguyen’s original labels. |
| Minority accounts available for verification | At least 100 distinct accounts on the smaller predicted A/B side of the common cohort. For a tie, assess precision on both sides. Report separately how many double-coded development users both coders assigned to the minority side. |
| Attainable precision of the primary contrast | Hold the pair sets and side totals fixed. Use 999 seeded uniform permutations of account labels (seed `20261209`, independent stream). Require median projected dyadic 95% interval half-width ≤ 5 percentage points. Count undefined widths as infinite, save the number of defined draws and encode an infinite median as `null`. |
| Emphasis of the same-post comparison | After restricting both endpoints to the common A/B-labelled cohort, count distinct targets receiving both eligible replies and reposts, irrespective of crossing. At least 300 makes the comparison central. Below 300 report the eligible subset and prioritise the three-layer comparison and bridge test. This row sets emphasis separately from topic qualification. |

**Decision rule.** If one topic qualifies, select it within the registered scope. If both qualify, use the registered or predeclared primary and retain the other for replication. If neither qualifies, take the blinded evidence to the next instructor checkpoint and agree on a narrower question. Record the choice, approval and reasons in the analysis decision log and section 12 before opening any contrast plot.

**Independent final validation.** Draw up to 200 new held-out users for the selected topic and obtain both coders’ independent returns. Require at least 100 distinct predicted-minority accounts in the common cohort whose minority stance both coders verify. Require the lower of the two coders’ inverse-probability-weighted held-out minority precision estimates to reach 0.80. Report both estimates with intervals and denominators. If extra minority accounts need verification, draw them in seeded random order and keep them separate from training and the held-out precision estimate. If either final requirement fails, record unresolved measurement error and withhold the affected substantive conclusions.

**Common cohort.** Form each layer's set of participants on eligible labelled edges, intersect the three sets once, and induce every layer on that fixed cohort. Report active senders, recipients and both directions per layer. Repeat on the union and on layer-specific cohorts to show who the restriction removes.

### 3.7 Analysis

**A. Directed mixing (RQ1).** Primary unit: distinct directed actor–target pair per layer. Cross-side share c_ℓ = (pairs with different labels) / (all eligible pairs). Report the 2×2 directed mixing matrix per layer with counts and row percentages, and the shares in both directions (A→B, B→A). An undefined denominator is reported as undefined. Event-counted shares are a sensitivity analysis.

*Worked denominator check (unit test):* A1 reposts B1 four times, A1 reposts A2 once, B1 reposts B2 once → six events, three ordered pairs; cross-side share 4/6 by event and 1/3 by pair.

**B. Degree-preserving null (RQ1, L04).** Hold the node set, the labels and each node's in- and out-degree in that layer fixed; randomise the simple directed graph (no loops, no duplicate arcs). Report the observed share, null mean, null interval and observed minus expected in percentage points. Quick benchmark: with side A supplying 80% of outgoing ties and receiving 90% of incoming ties, random stub matching predicts 0.8 × 0.1 + 0.2 × 0.9 = 26% crossings, so a universal 50% reference would be wrong.

**C. Same-post comparison (RQ1).**
- Eligible target posts: labelled reacting accounts in both compared layers, whether or not any reaction crosses sides.
- For each post and layer, count each reacting account once and compute its cross-side share.
- Subtract the two shares within each post, then average with equal weight per post.
- Repeat for posts receiving all three layers.

Show four estimates side by side: (1) all-post actor–author pairs; (2) actor-once-per-post counts on all eligible posts; (3) the same restricted to posts shared by both layers; (4) the equal-weight within-post difference. Each step changes one choice, so the reader sees which choice moves the answer.

| Example | Replies | Reposts | Within-post difference |
|---|---:|---:|---:|
| Post 1 | 16/20 (80%) | 4/5 (80%) | 0 points |
| Post 2 | 1/5 (20%) | 4/20 (20%) | 0 points |
| Pooled | 17/25 (68%) | 8/25 (32%) | Equal-weight mean: 0 points |

The comparison controls the content and author of each target post. Users still choose whether to reply or repost, so the result remains observational.

**D. Meaning of crossing (RQ2).** Randomly sample retained cross-side reply and quote events by layer and direction: 30 per non-empty cell (up to 120; reduced from 50 for a one-person workload), plus 40 within-side reference events drawn by the same rules. Phi Hung Nguyen codes all items; a teammate independently codes the approved full sample or a seeded random half. Coders read the actor's text with the parent or quoted text where recoverable. Categories: agreement/support, disagreement/rebuttal, information-seeking, other, unclear; hostility coded separately from position. Report sampling fractions, agreement before adjudication, weighted proportions with intervals, and missing context. A reply counts as cross-side contact even if it rejects the post.

**E. Bridges on held-out relations (RQ3, L03, L07, L11).**
- Split unordered user pairs into folds, keeping both directions, repeated actions and all layers of a pair together.
- Rank accounts on fold 1 by distinct opposite-side partners.
- On fold 2, remove the top 1%, 2%, 5% and 10% of the eligible cohort. Compare the retained share of fold-2 cross-side links (original denominator fixed) with 500 random removals matched on fold-1 in/out-degree and side, and with a high-degree baseline.
- Swap the folds and report both.
- Describe who bridges: degree versus k-shell index (L11, Kitsak et al.) versus betweenness (L03) as predictors of fold-2 cross-side partners.
- Also show concentration curves of crossing pairs by sender, recipient and overlap across layers.

"Bridge" is a structural description. Removal is a hypothetical network experiment, not a recommendation or a behavioural claim.

**F. Inference.**
- Pool the layers in one model of the binary crossing outcome with layer indicators (gives the raw differences).
- Use a dyadic cluster-robust variance that allows dependence through shared endpoints in either role (Aronow, Samii & Assenova 2015), verified on small synthetic networks before use.
- Actor-cluster and target-cluster bootstraps as sensitivity.
- For the same-post estimate: bootstrap target authors together across layers and repeat leaving out one target author at a time.
- Holm adjustment across the three contrasts.
- Keep three sources of uncertainty distinct: sampling/labels, finite-archive description, null variation.

**G. Sampler validation (G1).** Pair and event samplers have passed exact implementation checks. Start each production layer/unit with four chains, 12 warmup sweeps, one sweep between saves, 512 draws per chain and a 0.10 three-endpoint move probability. Publish null intervals and tail probabilities only at rank-normalised/folded split R̂ ≤ 1.01 and ESS ≥ 1,000 for the share and both quantile indicators. Double draws up to 4,096 per chain. Report the analytic benchmark, observed share and diagnostics if calibration fails.

**H. Sensitivity table.** Use analysis plan §10, including k = 1, 3 and 5, the 0.05 cutoff perturbation, the fixed-cohort comparison, release-coverage checks and the predeclared human-label subset. Record what ran, its eligibility and denominator. Several production variants still require implementation.

**I. Supporting analyses.** S1: fixed panel labelled from evidence posts, weekly authored reply/quote cross-side shares 12 weeks around 7 October 2023, counts per bin, placebo dates fixed in advance, composition and behaviour reported separately, no causal claim. S2: one benchmark paragraph comparing with Conover and An et al., noting the combined Twitter mention/reply layer and the differences in platform, period, topic and labels.

### 3.8 Course concepts we use (PDF pages in the linked editions)

| Lecture | Pages | How we use it |
|---|---|---|
| L01 Introduction | 29–84 | Nodes, actions, ordered pairs, direction, in/out-degree, strength; one raw example per layer |
| L02 Statistical properties | 37–83 | Reciprocity, directed mixing matrix, assortativity by stance vs degree correlation; why a benchmark must keep heterogeneous activity |
| L03 Centrality | 13–67, 76–90 | Popular recipient vs shortest-path intermediary vs direct cross-side contact; betweenness as a secondary bridge descriptor |
| L04 Random graphs | handout 10–15, 45–69 | Which margins a null preserves; correct reading of p-values |
| L05 Communities | handout 22–38, 61–75 | Secondary check: communities vs independent stance, modularity, NMI with a permutation baseline |
| L06 Scale-free networks | handout 8–24, 45–51, 83–95 | In/out-degree CCDFs; concentration of crossings; no power-law claim without separate evidence |
| L07 Percolation and robustness | handout 28–51 | Targeted vs random removal with the same budget; cross-side contact can vanish while the giant component survives |
| L08 Agent-based modelling | handout 18–28, 46–48 | Agents, neighbourhoods, update rule, control and order parameters (optional extension) |
| L09 Threshold models | 31–37, 57–85, 101–106 | Simple vs complex contagion; verification and the three validation steps |
| L10 Epidemic spreading | 23–62 | Background only: an interaction archive has no infection states or transmission rates |
| L11 Social networks | handout 8–24, 28–42, 77–88, 99–109 | Homophily measured against rewired networks; homophily vs influence vs shared environment; echo chambers need exposure; k-shell spreaders |

### 3.9 What we will not claim

Exposure, persuasion, opinion change, causal effects of events, platform effects from a single historical comparison, or a full-population estimate from an archive limited to surviving accounts and English-language material.

### 3.10 Optional extension (dropped for the one-person plan; revisit only if gate G4 passes early)

Choose one, if the core can already be rebuilt:
- **Bounded-confidence interaction model** (L08, L11, recommended): agents with an opinion from their label repost when |x_i − x_j| < ε and reply or quote with a probability that rises with |x_i − x_j|. Validate in the three L09 steps: face, input (opinion distribution from labels), output (layer shares on held-out users).
- **Potential-reach simulation** (L09, L10): content flows author → reacting account. Seed a fixed number of degree-matched accounts on one side; activate after one, or separately two, distinct active neighbours; measure the opposite side's activated fraction after 1, 3 and 5 steps. Check a path, a diamond and disjoint sides by hand. Label the output as simulated opportunity conditional on the rule.

---

## 4. Team

### 4.1 Who does what

**Phi Hung Nguyen leads and carries all work streams:** A (data freeze, target-post joins, attrition tables, API samples, reproducibility package), B (stance propositions, codebook, labels, validation, conversation coding) and C (mixing, null samplers, same-post contrasts, bridge test, inference, report, checkpoint briefs, slides).

**What each teammate must still do,** because the brief requires it of every member or because the method needs a second person:

| Task | Why it cannot be skipped | Time per teammate |
|---|---|---|
| Attend both checkpoints and explain the question and the part they checked | Checkpoints test whether *the group* understands; a weak grasp can lower the grade or fail (brief s28–29) | about 2 h |
| The stance teammate independently codes the pilot, the 60-user development subset per topic, and up to 200 new held-out users. The RQ2 teammate independently codes Phi Hung Nguyen's approved allocation. | Independent returns support validation. | Reserve 4 h for the two development subsets and 40 min for the pilot pending a real timing check. |
| Clean-machine rebuild from the README (one teammate) and the final reading test (both) | "Full reproducibility"; an independent check of the report | 2–3 h |
| Present their own segment in the video | "Every group member presents" (brief s19) | 2 h incl. rehearsal |

The authorship statement and `CONTRIBUTIONS.md` record exactly who did what. Each member is graded on their own contribution (brief s12).

**Message for Phi Hung Nguyen to send privately**

> Could one of you take the stance coding and the other the conversation coding and independent rebuild? The first stance task is 20 statements per topic, with an internal target of 2 December so we can confirm the codebook before the development round of 60 users per topic by 7 December. I’ll send the codebook and separate private sheets. Please save your independent judgements before we discuss any ambiguous cases. Later we’ll validate stance on up to 200 new users and code up to 160 conversations. Shengliang has agreed to our formal check-in on Monday 7 December. I’ll confirm the time and meeting point with him. We’re aiming for the 10 December Q&A for our second checkpoint, and each of us will present our own contribution in January. Please let me know which role and dates you can cover.

### 4.2 Hour budget for Phi Hung Nguyen (estimate)

| Block | Hours |
|---|---:|
| Setup, download, repository, environment | 6 |
| Population construction, joins, attrition tables (A) | 20 |
| API samples and timing audit (A, reduced) | 4 |
| Stance: propositions, codebook, development and held-out coding, classifier (B) | 20 |
| Null samplers, mixing, same-post comparison, inference (C) | 24 |
| Bridge test and concentration (C) | 8 |
| RQ2 coding and analysis | 6 |
| Supporting analyses S1, S2 | 4 |
| Checkpoint briefs and attendance | 5 |
| Report writing and editing | 20 |
| Slides, script, recording | 8 |
| Reproducibility package | 5 |
| **Total** | **≈130** |

About 20 hours a week for six weeks, with a lighter first week because of other deadlines (2, 4–5 and 6 December) and the Real Analysis final in mid-December. Gates G3 and G4 decide what is cut if time runs short.

### 4.3 Working rules

- This GitHub repository holds code, team materials and aggregate outputs. Keep private data in separate storage. Work on branches and review changes against the tests before merging them into `main`.
- Sunday 30-minute self-review against this plan, with notes in `meetings/`: done, slipped, cut.
- Data interfaces fixed early (section 7.3), so each stream can be built and tested on the synthetic fixture before the full data exist.
- **Final reading test** (week 5): a teammate who did not build a section answers from the report alone: who entered the denominator; how we knew each account's position; whether the same posts or the same ten accounts could explain the contrast; what crossing looked like when two people read it; which statements stay valid if the effect is small or reversed. Fix any answer that needed an oral explanation.

---

## 5. Timeline

The final scheduled discussion is Monday 14 December. Q&A on Zoom on Thursdays 14:00–15:00 in lecture weeks. Mondays 7 and 14 December are "Final Project Discussion + Q&A" with all instructors.

### Week 1 · 29 Nov – 6 Dec · start, freeze definitions and prepare CP1

| Day | Tasks (Phi Hung Nguyen) | Long jobs running |
|---|---|---|
| Sun 29 | Data freeze completed. Open administrative items are listed in section 0. | Eight files verified |
| Mon 30 | Full Pass 1 and Pass 2 completed. Attrition tables, CP1 brief and private pilot sheets generated. | See full-run manifests |
| Tue 1 – Wed 2 | Confirm CP1 logistics and CP2 availability. Aim to complete both independent pilot returns by Wed 2. Start topicality review. | Check access to the existing development samples and original keys |
| Thu 3 | Prepare the CP1 walkthrough and share it with teammates for the Monday check-in. | — |
| Fri 4 – Sat 5 | Start development coding after codebook and allocation confirmation. | Verify aggregate provenance and private receipt paths |
| Sun 6 | Record approved design and conditional rules. Continue development coding and finish the diagnostic checks. | Verify recorded freeze and approval |

### Week 2 · 7 – 13 Dec · main push: topic decision, labels, first comparisons

- **Mon 7: formal CP1 check-in with Shengliang Zhu**, agreed by email. Confirm the time and meeting point. Present the attrition tables, available pilot evidence and open questions. Record attendance, feedback and actions. Log any changes the TA recommends before running G2.
- Mon 7: finish both independent development returns and Phi Hung Nguyen's remainder. Tue 8: fit, approve numeric cutoffs, score both frames and assess G2 under the approved rule.
- G1 exact sampler validation is complete. Check acceptance, convergence and effective sample sizes again on each real layer before reporting its null interval.
- Wed 9 – Sat 12, use the completed full extraction for the selected topic. Build the labelled cohort and real layer tables, directed mixing estimates, null comparisons and same-post estimates.
- **Thu 10: CP2** (fallback Mon 14): bring the blinded decision or unresolved blockers. Bring preliminary analyses if outcome commands have been authorised. Finish the deferred dictionary audit and routine traces by Sat 12.
- Sun 13: **gate G3**, minimum viable result: RQ1 with intervals, rebuilt by `make core`. If the Real Analysis final falls this week, G3 may move to Wed 16; record it in section 12.

### Week 3 · 14 – 20 Dec · complete the core

- Mon 14: discussion session (fallback CP2).
- Held-out validation: both coders independently label up to 200 new users. Budget additional independent minority verification if required.
- RQ2: Phi Hung Nguyen codes up to 120 cross-side and 40 within-side events. The teammate independently codes the full sample or seeded half under Phi Hung Nguyen's approved allocation.
- RQ3 held-out bridge test; sensitivity table; S2 benchmark paragraph; S1 weekly series only if time allows.
- Sun 20: **results freeze**; gate G4.

### Week 4 · 21 – 27 Dec · exhibits and writing (light days 24–26 Dec)

Final figures from result files; draft sections 3–6 of the report.

### Week 5 · 28 Dec – 3 Jan · full draft and independent checks

Full draft by Thursday 31 December; teammate clean-machine rebuild and final reading test by Sunday 3 January; fix what they find.

### Week 6 · 4 – 10 Jan · presentation and submission

Mon 4 slides v1 and video script sent to teammates · Tue 5 rehearsal 1 (all three, online) · Wed 6 test recording and audio check · Thu 7 rehearsal 2 · Fri 8 final recording; final proofread · Sat 9 package and checklist (section 13) · **Sun 10 internal upload target** · Mon 11 official submission deadline (confirm time on OLAT).

### Gates

| Gate | Date | Passes when | If it fails |
|---|---|---|---|
| G1 | Passed ahead of 9 Dec | Exact sampler tests documented in `docs/task_reports/T5.md` and the event-sampler checks in T7 | Where a real-layer diagnostic fails, show the observed share and analytic benchmark and withhold the uncalibrated interval |
| G2 | Tue 8 Dec, pending | Blinded development and feasibility criteria in section 3.6 under Phi Hung Nguyen's approved rule | Use the predeclared branch in section 3.6 and bring the evidence to CP2 |
| G3 | Sun 13 Dec | RQ1 with intervals rebuilds from scratch | Cut S1 and the same-post ladder to estimates 1 and 4; finish RQ1–RQ3 core only |
| G4 | Sun 20 Dec | Core exhibits rebuild and independent held-out precision and minority verification are reported | Record unresolved measurement and withhold affected conclusions. Keep the extension dropped. |

---

## 6. Work packages and definitions of done

All work packages are led by Phi Hung Nguyen. "Teammate" marks the parts that need another member.

| WP | Done when |
|---|---|
| S Setup | Template and example papers in the repo; emails sent; CI green on the fixture |
| WP1 Population and joins | Attrition tables for both topics; ten hand-traced examples per layer; join rates reported |
| WP2 API samples | Approval recorded at CP1; random-baseline pilot documented (already run); seed sample only if time allows; source-post resolution rate; identifiers hashed at write time |
| WP3 Stance | Frozen propositions; development set and held-out set of up to 200 users; teammate double-coding; confusion matrix, per-side precision/recall, kappa, coverage |
| WP4 Mixing, nulls, same-post | Sampler tests pass; RQ1 exhibits with intervals; same-post ladder (all four estimates, or 1 and 4 if G3 cuts) |
| WP5 Meaning | up to 160 events coded; teammate double-coding; pre-adjudication agreement; weighted category shares |
| WP6 Bridges | Held-out removal curves with matched controls; both fold orders; predictor comparison |
| WP7 Supporting | S2 benchmark paragraph; S1 weekly series if time allows |
| WP8 Optional extension | Dropped unless G4 passes early |
| WP9 Report | Word count and template checked; every number matches `results/` |
| WP10 Video and slides | 20:00 ± 0:30; every member presents (teammates); audio checked on another machine |
| WP11 Reproducibility | Teammate's clean-machine rebuild log attached; discrepancies resolved |

---

## 7. Repository and reproducibility

### 7.1 Layout

```
README.md            how to run, runtime, hardware, data access
analysis_plan.md     frozen plan (tag plan-v1) and change log
CONTRIBUTIONS.md     who did what, by work package
environment lock     pinned versions
Makefile             make data | core | rq2 | rq3 | supporting | figures | all | test
config/              propositions, dictionaries, thresholds, seeds, windows
scripts/download.py  Zenodo downloads with checksums
src/                 extraction, joins, labels, mixing, nulls, same-post, bridges, inference
tests/               unit tests and a synthetic fixture (inherited fields, direction,
                     duplicates, hold-out split, null invariants, the three-edge example)
results/             machine-readable outputs with a result manifest
figures/             generated from results/ only
report/              OLAT template source
checkpoints/, meetings/
data/                git-ignored local raw and derived data
```

### 7.2 Rules

- No raw data, post text, identifiers or political labels in the Git repository.
- Every figure is generated from `results/`; a script checks that numbers in the report match result files.
- Fixed seeds in `config/`; every output records its configuration and Git hash.
- `make test` has a 60-second default-suite budget. CI includes separately marked slow checks.

### 7.3 Interfaces between work streams

- A → B, C: `interactions_<topic>` (actor, target, layer, target_post_id, time, time_kind = action | source_post, flags); `users_<topic>` (user, activity, evidence-post IDs).
- B → C: `stance_<topic>_<method>` (user, side ∈ {A, B, mixed, neutral, insufficient}, confidence, evidence IDs).
- C → all: `results/*.json` plus the manifest.

### 7.4 Submission package

- Code archive with README and access instructions for published data.
- Private submission data: derived tables, annotations and the API samples needed to rebuild every result (pseudonymised; no raw text or account identifiers), so a marker can run the full pipeline. Live API content changes over time, so record-level results rely on the frozen collected sample.
- A small synthetic fixture for an offline run.

---

## 8. Report blueprint (7,000–8,500 words or 12–15 pages; OLAT template)

All sections are written by Phi Hung Nguyen; teammates review sections 3–7 in the final reading test.

| Section | Words |
|---|---:|
| Abstract | 200 |
| 1 Introduction and contributions | 800 |
| 2 Related work (data and Bluesky studies; stance and polarisation; interaction layers) | 900 |
| 3 Data and population construction | 1,000 |
| 4 Measuring stance | 800 |
| 5 Network methods and inference | 900 |
| 6 Results (RQ1–RQ3; supporting S1–S2) | 2,100 |
| 7 Discussion and limitations | 900 |
| 8 Ethics and reproducibility | 300 |
| 9 Conclusion | 250 |
| Authorship statement | 80 |
| **Total** | **8,230** |

Confirm in the template whether captions and references count. Results open with observed differences and their denominators, then take the rival explanations one at a time.

**Main exhibits (maximum six):**
1. Eligibility and stance audit: both topics, every filter step, where the minority side was lost, held-out validation, the recorded basis for the topic choice.
2. Three layers and their directed mixing matrices, with a schematic of the arrow, counts and row percentages.
3. Observed crossings against degree-preserving references per layer, plus a contrast panel with unit and uncertainty.
4. Same-post comparison: the four-step ladder, both directions, eligible post counts, coverage lost.
5. Held-out bridge test: retained cross-side links under each removal rule with reference bands.
6. Meaning of crossing: coded categories by layer and direction with intervals and missing context.

Supporting material (appendix or supplement): dictionary and label validation details, sensitivity table, degree distributions, null diagnostics, weekly series, benchmark comparison, API timing audit.

Captions state population, unit, denominator, window and the meaning of intervals.

---

## 9. Video and slides (20 minutes)

| Time | Presenter | Content |
|---|---|---|
| 0:00–2:00 | Phi Hung Nguyen | The question and what is new |
| 2:00–7:00 | Phi Hung Nguyen | Data, population construction, topic decision, stance proposition |
| 7:00–10:00 | Teammate 1 | Stance validation and reliability: how the independent second coding was done and what agreement it reached |
| 10:00–16:30 | Phi Hung Nguyen | Main contrast, null, same-post check, bridge test |
| 16:30–19:00 | Teammate 2 | What cross-side replies and quotes meant (RQ2, which they double-coded) and the reproducibility check they ran |
| 19:00–20:00 | All three | One take-away each |

Teammates present the parts they actually contributed to, so the video shows each person's contribution honestly. Phi Hung Nguyen sends the script and slides on 4 January; rehearsals on 5 and 7 January. One question and one readable result per analytical slide. Rehearse explaining a raw 2×2 matrix and a null interval without notes. Recording: headset or external microphone, quiet room, 1080p, 16:9 slides with the presenter's name in the footer, MP4 (H.264), slides exported to PDF in the same order.

---

## 10. Checkpoint briefs

**CP1 (Mon 7 Dec, agreed with Shengliang Zhu).** Time and meeting point remain to be confirmed. Phi Hung Nguyen leads. Each teammate explains the main question and the part they will check. The aggregate handout covers RQ1–RQ3, the stance propositions, population, topic rule, null model and ethics. Bring the attrition tables, available results from the 20-statement pilot per topic, one ambiguous coding example and the three-edge example. Ask the instructors the following questions.

1. Do the stance propositions and any narrowing fit the registered project?
2. Is the Failla v3 dataset acceptable with an empty licence field?
3. Is our handling of political labels sufficient (pseudonymised, aggregates only, no quotations)?
4. Do you approve the API samples (public endpoints, hashed identifiers, deletion path)?
5. Does this check-in count as our first checkpoint, and which session should we use for the second?
6. Russia–Ukraine has 826 accounts in the pre-labelling common cohort compared with 3,177 for Israel–Palestine. If the independently supported minority is too small, would a replication, a narrower two-layer comparison or dropping the topic best fit the registration?

**CP2 (Thu 10 Dec; fallback Mon 14 Dec).** First mixing matrices, common-cohort losses, a null diagnostic, a same-post example, the validation table. Ask whether the interpretation survives the main coverage limitation. Record feedback and owners of the resulting actions.

---

## 11. Risks

| Risk | Likelihood | Impact | Response |
|---|---|---|---|
| Stance proposition unreliable | Medium | High | Review the 20-statement pilot per topic before the design freeze. Record revisions and re-code affected examples. |
| Minority side too small | High | Medium | Apply the same blinded G2 criteria to both topics. The smaller pre-labelling cohort leaves Russia–Ukraine less room to reach 100 verified accounts. |
| Few matched posts for the same-post comparison | Medium | Medium | Report the eligible subset; three-layer comparison and bridge test become the axis |
| Label error concentrated on the minority side | Medium | High | Per-side precision; error propagated in the sensitivity table |
| Null sampler or variance estimator wrong | Medium | High | Gate G1 exact tests; synthetic-network checks |
| Target joins poor or uneven by activity | Medium | High | Join rates and missingness by activity; claims restricted to recoverable targets with bounds |
| Licence or access change for Failla v3 | Low | High | Download and checksum now; email the authors; ask at CP1 |
| API blocked or slow | Low | Low | Core does not depend on it |
| One person carries about 130 hours alongside other courses | High | High | Reduced scope (section 12); long jobs run unattended; gates G3 and G4 cut the rest |
| Independent coder unavailable | Medium | High | Confirm availability before coding. Phi Hung Nguyen must predeclare any alternative allocation from `analysis_plan.md`. Record unmet independent reliability explicitly if the team cannot obtain it. |
| Teammates unprepared for checkpoints or video | Medium | High for them | Send the one-page brief two days before each checkpoint; script and rehearsals in week 6 |
| Phi Hung Nguyen unavailable for a week | Low | Very high | Fixed interfaces and a repository a teammate can rebuild; G3 minimum result first |
| Scope creep | High | High | Gates G3 and G4 |
| Missed checkpoint | Low | Very high | CP dates with fallbacks; attendance recorded |

---

## 12. Change log

| Date | Change | Reason |
|---|---|---|
| 29 Nov | Merged plan adopted: research design from Codex, project management from Claude, held-out bridge test from Claude | Comparison of the two drafts |
| 29 Nov | Topic gate uses measurement quality only | Cross-side counts and layer stability are outcomes |
| 29 Nov | Same-post eligibility ignores crossing; result described as observational | Avoid outcome-based selection; users still choose the reaction type |
| 29 Nov | API random sample kept as baseline; seed sample added; 2.3 h called a key difference until validated | Two samples answer different questions; lag needs the source post's `createdAt` |
| 29 Nov | 47.7% inherited-quote finding reported as data construction, not compared with An et al.'s 48.6% | Different denominators and phenomena |
| 29 Nov | No team meeting on 30 Nov; Phi Hung Nguyen carries all work streams from today; teammates keep checkpoints, second coding, rebuild test and their video segments (v1.1) | Phi Hung Nguyen's decision |
| 29 Nov | Scope for one person: held-out stance set 200 users (was 300); RQ2 sample 120 + 40 events (was up to 200 + reference); API seed sample optional; S1 optional; optional extension dropped; G1 moved to 9 Dec and G2 to 8 Dec | Workload of about 130 hours with other deadlines in week 1 |
| 29 Nov | Downloaded and verified Failla v3, all eight files | Pinned inputs and checksums are recorded in the manifest linked in section 0 |
| 1 Dec | Recorded the full Pass 2 review, pre-labelling denominators, protected-return workflow and open technical tasks in section 0 | The source data support feasibility checks now. Topic selection, empirical estimates and human validation still require separate evidence. |
| 1 Dec | Documented the T15–T16 proposal to split the 8 Dec topic decision from final independent validation. Phi Hung Nguyen’s approval is pending. | The original G2 required held-out checks scheduled for 14–20 Dec. Section 3.6 now shows the interim development tests and retains both final minority-side requirements. |
| 1 Dec | Updated CP1 to Monday 7 Dec. The time and meeting point still need confirmation. | Shengliang Zhu accepted Phi Hung Nguyen’s request for a formal check-in the following Monday in the 30 Nov email thread. |
| — | Propositions and design rules frozen (`plan-v1`) | Sun 6 Dec |
| — | Learned numeric classifier cutoffs approved | Tue 8 Dec |
| — | Topic decision | Gate G2, Tue 8 Dec |

---

## 13. Final submission checklist (Saturday 9 January)

- [ ] Report in the OLAT template; 7,000–8,500 words or 12–15 pages under the template's convention
- [ ] Authorship statement last, matching `CONTRIBUTIONS.md`
- [ ] Every number in the report matches `results/` (check script passed)
- [ ] Every caption states population, unit, denominator, window and interval meaning
- [ ] Limitations: repost clock, survivorship and language coverage, label error, observational design, no exposure or causal claims
- [ ] References complete; datasets cited with DOI and version
- [ ] Code archive with README, environment lock, test report and the teammate's clean-machine rebuild log
- [ ] Data access instructions with checksums; private derived data and annotations included; no raw text or account identifiers
- [ ] Video 19:30–20:30; every member presents their own work; checked on another machine
- [ ] Slides PDF in the same order as the video
- [ ] Checkpoint notes for at least two meetings
- [ ] Internal upload target Sunday 10 January. Official deadline Monday 11 January 2027. Save the receipts.
