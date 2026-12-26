# Video script

> This file describes the earlier stance design. Use [the new outline](../final/video_outline.md).

The recording runs 20:00. Bracketed prompts are replaced with checked aggregates or a brief statement that the estimate is pending or undefined. Read the speaker notes at about 130 words per minute and allow the audience time to look at each exhibit. The visual references and report tags are cues for the slide editor.

## Slide 1 · Who talks across the divide?

**0:00–2:00 · Phi Hung Nguyen**  
**Message** · Compare interaction layers, then test what could account for their differences.  
**Visual** · Research-question slide with an invented actor-to-target schematic. See exhibit 2.

**Speaker notes**

When someone responds to a post from across a stance boundary, the action can take several forms. They might reply, quote the post in a separate message, or repost it. Those actions have different meanings and create different directed networks. We ask how often each kind of observed connection crosses the same stance boundary in the Bluesky archive.

Our first question is about frequency. We compare replies, quotes and reposts among a shared group of accounts. Then we ask how the comparison changes when all the reactions point to the same target post. That helps us see how much the comparison depends on the posts each layer reaches.

Our second question asks what the messages communicate. Human coders read a sample of replies and quotes and record the position expressed and whether the context was sufficient. A connection across a boundary can represent support, rebuttal or a request for information. The graph gives the direction of the connection. The coding adds evidence about the exchange.

Our third question concerns accounts that seem to connect the two sides. We rank accounts on one set of relations and test whether the ranking identifies connections in a separate set. We compare those removals with degree-based and matched references.

In the drawing, read the arrow from the reacting account to the target author. That convention carries through the matrices, the null comparisons and the held-out test. We will start with how an archive record becomes an eligible arrow and how we measure each side of the boundary.

## Slide 2 · From a record to an arrow

**2:00–3:45 · Phi Hung Nguyen**  
**Message** · Every layer uses the same target direction and an explicit archive clock.  
**Visual** · Exhibit 2 schematic. Annotate with the aggregate target-join audit from `pass2_diagnostics_v0.json` when needed.

**Speaker notes**

We start with the pinned Bluesky release and its post archive. Each arrow starts with the account that reacted. For a reply the target is the immediate parent. For a quote the target is the quoted post. For a repost the target is the shared post. We resolve the target record and check that its author agrees with the reference. Apply that convention consistently and the rows of a mixing matrix always describe senders.

The archive stores some fields inherited from the original post. If someone reposts a reply, that repost can carry the original reply fields. We classify reposts first so the inherited field does not create an extra reply. A genuinely authored record can still contain both a reply and a quote.

The clocks also differ. Authored replies and quotes have recorded action times. A repost carries the shared post's time. The layer comparison therefore describes reactions to material in the archive window. Any weekly analysis of activity uses authored actions with recorded action times.

Before counting edges, we account for duplicates, conflicting identifiers, unresolved targets and self-edges. The reconciliation also checks the archive against the release's separate interaction file. Point out [the largest relevant coverage loss] and give its denominator. The released archive defines the set of interactions we can observe, so the next slide follows that set through the topical and cohort filters.

## Slide 3 · Where the eligible cohort changes

**3:45–5:25 · Phi Hung Nguyen**  
**Message** · The attrition exhibit ties topic selection and coverage to recorded eligibility rules.  
**Visual** · Exhibit 1 attrition and decision panels. Use the two `attrition_v0_*` JSON files and `deciding_number_v0.json`.

**Speaker notes**

This table follows each candidate topic through the same eligibility sequence. Begin with the candidate actions, then follow the rows for resolved targets, clean records and targets in the archive window. The topical match and language condition apply to the target. A brief reaction can still be included if its target qualifies. Each row has a denominator so we can distinguish an occasional loss from a filter that changes the population substantially.

We reserve a share of eligible authored posts for stance evidence. We then remove those posts and copies of their text from the interactions used for analysis. The table identifies the loss from that separation and from requiring enough distinct evidence posts for each account. The final analysis requires both ends of a relation to have eligible stance assignments. The main comparison takes the accounts that enter all three layers before inducing the layer graphs.

Show [the two candidate topic totals], then [the recorded measurement and feasibility evidence for the approved choice]. Explain which step accounted for [the largest measured loss in the smaller side] using its starting denominator. If the report includes only one topic at this stage, show the branch in the written decision record and keep the reason visible. The data audit and the measurement gate were designed to make that choice before looking at the crossing comparisons.

## Slide 4 · What a stance assignment measures

**5:25–7:00 · Phi Hung Nguyen**  
**Message** · Assignments describe a predefined proposition using independent authored evidence.  
**Visual** · Exhibit 1 evidence split and assignment coverage; show the approved proposition from the frozen plan as a slide cue.

**Speaker notes**

For the approved topic we wrote a concrete proposition before measuring the network outcome. Introduce [the approved proposition] and explain the two directions in ordinary language. The labels describe an account's expressed stance on that proposition in the available evidence. The coding includes separate possibilities for mixed, neutral and insufficient evidence. Those outcomes make the coverage of the binary comparison visible.

The evidence comes from authored posts that were reserved for this purpose. The network is built after removing the reserved records and their exact text copies from the eligible analysis rows. That separation matters because we want the stance evidence and the network comparison to have distinct roles. The eligibility rules further require enough reserved posts to assess an account.

The development set is used to fit the text model and choose thresholds. Cases that do not clear the thresholds can remain unassigned. We archive those thresholds before proceeding with the planned held-out evaluation. Display [development coverage and its denominator] once available. The eligible accounts form a specific study population and the thresholds affect which part of it can enter the mixing comparison.

Nicola will explain how the two coders worked independently, what agreement tells us about their judgments, and how the held-out set checks the classifier.

## Slide 5 · Independent stance coding

**7:00–8:25 · Nicola**  
**Message** · Paired human judgments measure the reliability of the stance rubric.  
**Visual** · Exhibit 1 reliability panel with the aggregate confusion table and paired denominator.

**Speaker notes**

I coded [the completed development reliability or held-out set, as applicable] as coder A. Claudio independently coded the full development reliability set and a stratified half of the held-out set. The sheets showed the reserved evidence in a separate order for each coder. We used the same proposition and rubric. The workflow kept the coders' returns separate, so each person finished their judgments before seeing the other's. We saved the original returns before discussing disagreements. Those original paired judgments are the basis for this agreement table.

Read the diagonal as cases on which we agreed. Elsewhere the table shows which distinctions caused disagreements. We report [the paired count] and [raw agreement with its interval] alongside the prespecified collapsed categories. That makes it possible to see whether disagreements are mainly about which side an account takes or about whether there is enough evidence for a side.

If both coders meet the category-count rule, point to [Cohen's kappa and its paired interval, if defined]. Otherwise, show [the categories that triggered the rule] and the category-specific agreement estimates with their intervals. Sparse judgments can make a single summary misleading. Read one row of the table and tell the audience what a disagreement in that row means for the stance measurement.

## Slide 6 · Does the classifier generalise?

**8:25–10:00 · Nicola**  
**Message** · Held-out precision, recall and coverage answer different questions about the classifier.  
**Visual** · Exhibit 1 validation panel. Use `[held-out aggregate JSON and checked values]`.

**Speaker notes**

The classifier's evaluation uses a separate set of accounts. Those accounts were held out from development, and the thresholds were fixed before we evaluated their returns. The sample design records the chance that each sampled account was selected. Where the report uses weighted metrics, those probabilities account for sampling strata that appear at different rates in the evaluation set.

Precision asks how often a prediction for a side agrees with the reference among accounts predicted to be on that side. Recall asks how often the classifier finds that side among accounts the reference puts there. Coverage asks how many evaluated accounts receive either binary assignment at all. Read [each side's numerator and denominator] and [coverage] from the slide. Compare them with [the recorded baseline] and mention [the largest difference between the independent references] if it matters to the conclusion.

Use the abstention row to show which cases are missing from the binary network comparison. If an interval is wide or a side is sparse, say which claims the available evidence supports. This is important even when the two coders reach acceptable agreement. Agreement measures the rubric on the sampled material, while the classifier metrics help us decide how to read the layer comparison. Phi Hung Nguyen will now show that comparison.

## Slide 7 · What differs across layers?

**10:00–11:30 · Phi Hung Nguyen**  
**Message** · Compare the layers on one eligible cohort using the directed pair denominator.  
**Visual** · Exhibits 2 and 3 contrast panel. Use `{{res:rq1.pooled_pair_lpm.contrasts.reply_minus_repost.effect_pp|2}}` only after the real result exists.

**Speaker notes**

Read the matrix from row to column. The row tells you the sender's side and the column the target author's side. The diagonal contains within-side pairs. The off-diagonal contains crossings. For each layer the denominator is the number of distinct ordered pairs in that layer on the common cohort. An account can act as a sender or receive a reaction, so reversing the arrow counts as a different pair.

Point out [the relevant row count and row percentage] and then [the observed share and eligible pair count for each layer]. The contrast plot summarises differences in percentage points. For example, read [the reply-minus-repost estimate and its dyadic interval] aloud and show where it lies relative to zero and the predeclared practical threshold. The interval accounts for repeated endpoints across the pairs. The raw matrices make the observed counts and direction visible alongside the contrast.

At this point we have described the observed differences. The layers may have unequal distributions of incoming and outgoing relations, so accounts' activity and popularity can affect the baseline for crossing. To evaluate that possibility, the next slide holds the degree sequence fixed within each layer and compares the observed network with rewired versions.

## Slide 8 · How much crossing follows from degree?

**11:30–13:00 · Phi Hung Nguyen**  
**Message** · Compare each observed share with the corresponding directed reference and inspect its diagnostics.  
**Visual** · Exhibit 3 observed-versus-reference panel. Use `results/rq1.json` under `null_references`.

**Speaker notes**

This panel asks what crossing would look like if the observed number of incoming and outgoing partners for every account were fixed, but partner assignments were rewired under the reference model. We also keep stance assignments fixed. Directed rewiring preserves a sender's number of outgoing partners and a target's number of incoming partners. The reference therefore respects the activity and popularity that each account brings to the observed layer.

The dot is [the observed share]. The band shows [the reference interval and its definition]. Read one layer from left to right and explain whether the observation is inside or outside that range. Then use the axis to describe [the observed-minus-reference comparison] in the same units. State [which diagnostic reached its threshold, or where the diagnostic left the comparison unresolved]. A narrow reference interval tells us about this particular reference distribution. The dyadic interval from the previous slide answers a different uncertainty question about the observed contrast.

Degree is only one explanation. Two layers might preferentially reach different posts, and those posts may have very different audiences. We next restrict the comparison to reactions to the same observed target and show how the estimated contrast changes through that restriction.

## Slide 9 · What changes on the same post?

**13:00–14:40 · Phi Hung Nguyen**  
**Message** · The ladder shows how target matching and post weighting change the comparison and its coverage.  
**Visual** · Exhibit 4. Use the same-post panel from `figures/rq1.png` and `results/rq1.json` under `same_post`.

**Speaker notes**

Follow the four points from left to right. The first uses distinct actor-to-author pairs. The next counts an actor once per target post within each layer. The third restricts the comparison to posts observed in both compared layers. The final step gives each of those posts equal weight, by comparing the two layer shares within each post and averaging the post differences.

At each step the denominator changes. Read [the matched post count] alongside [the available posts and coverage lost]. Show [which direction retained enough data for an estimate] and [the direction-specific result or undefined status]. For a directional comparison the denominator uses senders on the relevant side. This helps the audience see whether the pooled comparison is driven by the side with more eligible reacting accounts.

Then trace [how the estimate changed across the ladder] and read [the equal-post estimate and target-author interval]. The interval resamples authors with their matched posts, so several posts by one author remain together. Reactions to the same post share the target content and author, while the choice to reply, quote or repost can still reflect who was able and willing to react. Where coverage is thin, give the denominator enough time on screen to be read. The final network slide asks a separate question about the accounts that connect the two sides.

## Slide 10 · Do bridge accounts generalise?

**14:40–16:30 · Phi Hung Nguyen**  
**Message** · Evaluate training-ranked accounts on held-out directed relations with a fixed denominator.  
**Visual** · Exhibit 5. Use `figures/rq3_removal.png` and `results/rq3.json` for both fold orders.

**Speaker notes**

We split the network relations into two complementary folds. In the training fold, rank accounts by the number of distinct opposite-side partners. Apply the removal rules to the held-out fold and repeat with the fold roles reversed. This design asks if a ranking learned on one group of relations helps to identify connections on another group of relations. Explain [the unit kept together in the split] using the study protocol.

The horizontal axis gives the share of eligible accounts removed. The vertical axis shows the surviving crossing links divided by the original crossing links in the evaluation fold. The denominator stays fixed as the removal budget increases. Follow [the targeted removal curve and its value at the displayed budget]. Then compare it with [the matched random reference band] and [the high-degree rule]. Matching uses training-side and degree information because high activity can make an account appear important in several different rankings.

Show [whether the pattern holds in both fold orders], including any difference that affects interpretation. If a curve or band is undefined at a budget, state the applicable denominator or reason. Describe what the observed gap implies for the architecture of the held-out network under this hypothetical removal. The exercise concerns the surviving recorded links. Its interpretation depends on the observed cohort, the measured stance boundary and the split. Claudio will now return to the messages and show what the coding adds.

## Slide 11 · What did the crossing messages convey?

**16:30–18:05 · Claudio**  
**Message** · The coded event sample distinguishes message position from hostility and available context.  
**Visual** · Exhibit 6. Use `figures/rq2.png`, plus interval and missing-context entries in `results/rq2.json`.

**Speaker notes**

Nicola coded the full sample of replies and quotes as coder A. I independently coded a stratified half as coder B. The sample includes both directions of crossing and within-side references. We used the reacting message and the immediate target where context was recovered. We coded what the reacting message communicated, and we marked hostility and whether context was sufficient as separate judgments. We saved the independent decisions before discussing them.

The estimates apply to eligible events. Each sampling cell has a recorded selection probability and events receive weights that let the pooled proportions represent the full eligible frame. Draw attention to [the category estimate, its interval and its eligible denominator] for [the layer and direction on this slide]. Compare it with [the relevant within-side reference or cross-minus-within estimate]. State [the double-coded count and reliability result] and [the missing-context count or share with its denominator].

We can now distinguish a recorded reply or quote from the language the coder judged in that sample. Give [one aggregate takeaway supported by the weighted estimates]. If the interval or missing context makes the comparison uncertain, state that at the result rather than moving it to the end of the talk. I also checked the workflow independently, and the next slide shows that check.

## Slide 12 · Can the numbers be rebuilt?

**18:05–19:00 · Claudio**  
**Message** · An independent run traces displayed numbers through locked code and frozen inputs.  
**Visual** · Rebuild check card. Insert `[actual OS, revision, commands, discrepancy disposition and report-check output]` from Phi Hung Nguyen's clean-machine log.

**Speaker notes**

I started with [the actual clean checkout or extracted archives] and recorded [the operating system and revision]. I installed the pinned environment, checked the data receipts and restored the frozen annotations from the private package. I ran [the commands actually completed] and compared [the outputs covered by my run] with the submitted manifest. On this slide [point to the actual match or discrepancy summary]. If recorded runtimes or metadata changed, explain how we verified the displayed values independently of those fields. The report check compared each cited number with the rebuilt results at its stated precision. The guide and the log record [the actual remaining issue, if any] so the marker can repeat the same steps.

## Slide 13 · Three takeaways

**19:00–20:00 · All three**  
**Message** · Close with one supported takeaway per presenter.  
**Visual** · Three short takeaway lines drawn from exhibits 1, 3–6 and the rebuild log.

**Phi Hung Nguyen · 19:00–19:20**

The main network result is [the checked layer contrast and same-post conclusion]. It applies to the eligible accounts and recorded interactions in this archive. The held-out bridge comparison adds [the supported takeaway about the ranking]. Together they describe the structure of the observed interactions.

**Nicola · 19:20–19:40**

The stance evaluation tells us [the checked conclusion about agreement, precision or coverage]. It establishes which parts of the sample can support a binary comparison and where evidence remained ambiguous. That uncertainty carries into how we interpret the differences between the networks.

**Claudio · 19:40–20:00**

The conversation sample shows [the checked conclusion about the meaning of crossing, in its frame]. The independent rebuild reached [the documented disposition]. The submitted artifacts let a reader trace the claims back through the sampling and validation steps to the stated denominators.
