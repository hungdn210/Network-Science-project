# CP1 instructor Q&A

## Since 6 December: the follow-based design

The answers in this section are current. Later answers that mention stance labels, coders, propositions or G2 describe the original stance design. They remain accurate as a record of that design and of the gate it failed.

### Research questions

- **RQ1.** Among reactions to the same Bluesky post, how does follow-network overlap with the author differ between repliers and reposters? Is that gap different for Israel–Palestine and Russia–Ukraine posts than for matched general English-language posts from the same period? Quotes are a secondary comparison.
- **RQ2.** Do accounts that reach low-overlap authors on one set of account pairs keep doing so on held-out pairs, more than similarly active accounts?
- **S1.** Robustness over time: does the pattern look the same before and after the public opening on 6 February 2024?

Israel–Palestine is primary and Russia–Ukraine is the replication. [Follow-only branch in the analysis plan](../analysis_plan.md)

### Why did you drop the stance design?

The plan required development reliability of Cohen's κ ≥ 0.60 on A, B and not-assignable, with at least ten accounts per category for each coder. On 60 double-coded accounts per topic, the coders agreed on 26 for Israel–Palestine and 33 for Russia–Ukraine. Hand-calculated κ is about 0.14 and 0.29; the pipeline suppresses it because the categories are sparse. Each coder assigned only two or three accounts to side B, so the category rule could not pass even with perfect agreement. Nearly all disagreements set "not assignable" against side A, typically for sympathy without a stated policy position. The coders placed an account on opposite sides once in 120 accounts. [Development reliability rule](../analysis_plan.md)

### Isn't switching after seeing results a forking path?

The switch follows a rule written before any labels existed. Development reliability is a measurement check and contains no outcome. We have not computed any follow-based outcome. The comparison sample, its matching rules and its exploratory fallback go into the plan's deviation log before the first outcome is run. G2 records the branch with a dated line on Tuesday.

### What exactly is the overlap score?

For a reactor and an author, count the accounts both follow, after removing their direct link to each other. Convert the count to a percentile among pairs with comparable follow-list sizes, counting half of tied values. This matters because two accounts that each follow thousands of others share many followees by chance. Adamic–Adar, list-size-matched Jaccard and removal of the most-followed accounts are robustness checks against shared hubs.

### Why compare reactions on the same post?

The author and the content are then identical for both reaction types. Pooling across posts would compare replies to arguments with reposts of news or images. The choice of reaction remains observational, so the result describes who reacts how, not what a reaction type causes.

### Why add the tier without direct follow links?

Reposts often come from followers who see the post in their feed. If the reply–repost gap only reflected direct follow links, it would disappear among reactors with no follow link to the author in either direction. We report both tiers side by side. The Russia–Ukraine posts in the second tier are few, so that tier is descriptive there.

### What is the matched general English sample, and what does it add?

It will be drawn from English-language posts in the same archive that match none of the topic terms. Posts will be matched on month, engagement and the author's follower count, and the rules are fixed in the plan before any outcome is computed. We compare the within-post reply–repost gap between the political topics and this sample, not the raw overlap levels, because the within-post gap already removes differences between posts. We call it general rather than non-political, because it can still contain other political posts. If too few posts match or balance is poor, the comparison is reported as exploratory.

### What is new compared with Failla, Mesina and Rossetti (2026)?

They study February to September 2023 at the level of user–author pairs. They pool likes, reposts, replies and quotes when measuring reach in the follow network, study no political topics, and find a small group of exploring users without a held-out test. We compare reaction types on the same post, contrast two political topics with general posts, and test whether bridging accounts persist on held-out pairs. We do not claim to be first, only that this combination is ours. [Failla, Mesina and Rossetti, arXiv:2610.01971](https://arxiv.org/abs/2610.01971)

### What can S1 show, and what can it not?

Both periods use the same follow snapshot from around March 2024. S1 therefore tests whether the within-post pattern is stable before and after the opening. It cannot attribute a change to the opening, and posts further from the snapshot face more risk that follows formed after the interaction.

### Why is the quote comparison secondary?

Fewer posts receive all three reaction types. In the common cohort, 11,984 Israel–Palestine posts have a measurable reply and repost, and 3,973 also have a quote. For Russia–Ukraine the counts are 4,793 and 1,264. [Israel–Palestine feasibility](../results/proximity_feasibility_israel_palestine.json) · [Russia–Ukraine feasibility](../results/proximity_feasibility_russia_ukraine.json)

### How is the RQ2 bridging test protected against high-degree accounts?

Accounts are ranked by distinct low-overlap partners on a training set of pairs. Retention is tested on held-out pairs. The comparison is against random removals matched on training in- and out-degree, so a high-activity account does not count as a bridge just for being active.

## Background from the original design

### Why study Bluesky, and why use the Failla–Rossetti archive?

Bluesky lets us compare replies, quotes and reposts within one platform, with each reaction tied to a specific post. The pinned release supplies authored text and post-level references across the historical window, so the same target rule works across layers and the input can be verified against file hashes. The inference concerns eligible interactions in that release. [Data contract](../docs/data_contract.md) · [Publisher data paper](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0310330)

### Why not collect the historical sample from the live API?

A query today retrieves records still available when we ask, and the pilot used only the first page per sampled account. That makes it a limited check on retrieval and repost clocks, with coverage affected by deletion and account availability. The archive supplies the fixed population for the main analysis. Any further API sampling uses a separately frozen protocol. [Analysis plan](../analysis_plan.md) · [Timing audit](../scripts/api_timing_audit.py) · [AT Protocol repository spec](https://atproto.com/specs/repository)

### Why not use Jetstream if you want actual repost events?

Jetstream is an event stream with historical replay, but the event archive assessed in the project plan starts after our study window. A replay or repository snapshot is useful for a study of a covered period. It cannot supply the original action times for this earlier window. [Checkpoint brief](cp1_brief.md) · [Jetstream replay documentation](https://bsky.network/docs/jetstream-replay/)

### Is the release gap big enough to undermine your results?

The multiset comparison found 1,296,785{{res:release_gap.csv_reconciliation.csv_only|0}} CSV-only occurrences, or 0.849{{res:report_data_provenance.release_gap_csv_only_pct|3}}% of the CSV, and 99.35{{res:report_data_provenance.release_gap_absent_accounts_pct|2}}% of those omissions came from accounts with no valid archive posts. Loss is concentrated by account, and the missing accounts’ stances are unknown. The CSV lacks the post references and text needed to reconstruct topical ties or quantify lost matches to specific posts. [Release gap audit](../docs/release_gap.md)

### How will you handle survivorship and selective eligibility?

We restrict claims to observable archive interactions with recoverable targets and topical English target text. The stance analysis also requires assignable stances at both endpoints. We’ll show losses by stage and check sensitivity by excluding accounts with known omissions from all layers together. Where a defensible ceiling exists, we’ll bound the effect of adding missing eligible ties to the fixed cohort, while acknowledging that missing accounts and posts may also change cohort membership. [Coverage sensitivities](../analysis_plan.md)

### What clock does a repost use, and what does that rule out?

The archive’s repost row carries the shared post’s creation time. It supports comparing recorded reactions to posts in the window, while weekly action counts use authored replies and quotes and the late-target sensitivity drops posts with the shortest opportunity to attract reactions. An API timing check needs the repost record’s timestamp and a resolved original post timestamp to estimate lag. A gap between record keys is a separate timing diagnostic. [Data contract](../docs/data_contract.md#clocks-text-and-action-precedence) · [Timing audit](../scripts/api_timing_audit.py)

### How do you make the layer denominators comparable?

We resolve replies to the immediate parent, quotes to the quoted post and reposts to the shared post, and apply the same strict English topic rule to the target. Repost classification takes precedence so inherited reply and quote fields don’t create extra actions. For the stance analysis, we require binary labels at both ends of every eligible edge, intersect the sets of eligible endpoints across layers and keep ties within that fixed cohort. We count each directed pair once per layer and check sensitivity to counting events. [Data and cohort rules](../analysis_plan.md)

### Why does reciprocity differ by layer?

Reciprocity is the share of distinct directed ties with a reverse tie in the same layer. Replies can alternate naturally in a conversation. Reposts and quotes can draw many reactions to one author without a return reaction. Those are plausible explanations for the ordering we see. [Network description](../docs/task_reports/T30.md#metrics-and-figure)

### Why does repost in-degree have a long tail?

A single post can be shared by many people, and an author can receive reposts on multiple posts. In the Israel–Palestine layer, the median active account receives 4{{res:network_description_israel_palestine.layers.repost.in_degree.median|0}} repost events and the maximum is 8,328{{res:network_description_israel_palestine.layers.repost.in_degree.max|0}}. The distribution includes repeated actions between the same accounts. [Network description](../results/network_description_israel_palestine.json)

### Why describe the layers on the common cohort?

Intersecting the eligible endpoint sets gives all layers the same fixed account set. The pre-label description defines eligibility by reserved evidence availability at both ends of a tie. After restricting all ties to that set, an account can still be inactive in a particular layer. [Cohort construction](../docs/task_reports/T30.md#population-and-blinding)

### Why is the degree figure descriptive?

The curves show the share of active accounts in each layer with at least a given number of incoming or outgoing events. They describe the shape of the observed distributions. A test needs a specified comparison and a reference distribution or uncertainty calculation. The stance-mixing test uses a separate degree-preserving reference. [Degree figure](../figures/network_degree_israel_palestine.png) · [Analysis plan](../analysis_plan.md)

### What is the difference between a mixing matrix and assortativity?

A mixing matrix counts edges by sender and receiver group, so it shows which directions contribute. Assortativity compresses the matrix to a coefficient that measures the tendency to link within groups relative to the sender and receiver margins. [Terminology box](cp1_methods_examples.md#terminology-box)

### Why use a degree-preserving null?

Some accounts send or receive many more links than others, and the two stance sides can differ in size and activity. Keeping each account’s incoming and outgoing degree, label and cohort membership fixed asks whether the observed partners align with stance after conditioning on those margins. The event sensitivity uses a separate null that fixes incoming and outgoing event totals and allows repeat ties. [Null references](../analysis_plan.md)

### Why add directed triangle moves to ordinary edge switches?

Edge switches alone can leave valid simple directed graphs unreachable from one another under the same degree constraints. Reversing a directed triangle preserves every node’s in- and out-degree and connects configurations that simple switches can miss. Exact small-graph checks validate the implementation, and diagnostics on each real layer determine whether we report the null interval and tail probability. [Sampler validation](../docs/task_reports/T5.md) · [Null diagnostics](../analysis_plan.md)

### Why do you need dyadic standard errors if you deduplicate pairs?

Distinct pairs can share an account, including when that account sends in one pair and receives in another. Reciprocal and repeated cross-layer pairs also create dependence. The pooled dyadic sandwich accounts for shared endpoints and subtracts the unordered-pair contribution to correct double counting. [Inference derivation](../docs/task_reports/T6.md) · [Implementation](../src/wtad/inference.py)

### Why measure policy propositions when the benchmarks use left/right labels?

We can code an account’s expressed position on an immediate ceasefire in Gaza or continued international military assistance to Ukraine without guessing its overall ideology. An account can be mixed, neutral or insufficiently documented, and the primary graph uses assignable binary endpoints. Sympathy for civilians alone leaves the military assistance proposition unresolved. [Stance codebook](../docs/codebook_v0.md)

### Isn’t the evidence split circular if evidence and targets come from the same debates?

The topic rule defines both frames, but a seeded split reserves authored posts for stance evidence before measuring interaction. Reserved posts and exact text copies are excluded at analytic targets and authored action sources across both topics, and the model uses the reserved authored evidence. The split blocks direct reuse of the content while leaving selection by observable posting activity and possible overlap in themes or paraphrases. [Evidence split](../analysis_plan.md)

### Why do held-out coding and prediction deduplicate evidence in the same way?

Identical raw reserved texts share one slot before the cap. We keep its lowest numeric post ID and take the capped set in ascending ID order. That gives the classifier and held-out coders the same distinct evidence for an account and keeps a repeated text from crowding out a different one. Supplementary verification uses the same rule. Development fitting uses the issued sheets. [Evidence rule](../analysis_plan.md) · [Prediction evidence](../docs/task_reports/T28b.md#t32b--prediction-evidence)

### Why blind both the coders and the topic decision?

Nicola (coder A) and Claudio (coder B) code the full pilot and development reliability subsets independently. Nicola also codes the development training remainder and the topicality audit. For held-out stance and RQ2, Nicola codes all sampled rows and Claudio codes a seeded stratified half. The held-out half prioritises the predicted minority, while the RQ2 half is drawn within its sampling strata. Phi Hung Nguyen reviews the hand traces and repost text mismatches.

Coders work without seeing model scores, network roles or each other’s judgments, and we archive original returns before discussion. For topic selection, the width projection uses the eligible network and predicted side totals with shuffled assignments, so the observed contrast cannot steer the choice. [Coder roster](../config/coders.toml) · [Stance workflow](../analysis_plan.md)

### What does G2 decide, and what would a pass still leave open?

G2 qualifies topics before outcome analysis using independent development agreement, grouped out-of-fold minority precision and its lower Wilson bound, predicted minority size in the common cohort and projected interval half-width. The labelled matched-post count sets how prominently we report the same-post estimate. A missing required input leaves G2 pending. A pass still requires final independent verification of minority labels and weighted held-out precision against both coders before we make substantive claims. [Gate rules and topic branches](../analysis_plan.md)

### Doesn’t comparing reactions on the same post identify a causal effect?

It holds the observed target content and author fixed and compares the cross-side fraction of distinct reactors in each eligible layer. Reactors can differ across layers, and we don’t observe who saw a post or had a chance to respond. We average post-level gaps over posts with both eligible reaction types and resample authors as blocks, so the estimate describes that selected set. [Same-post comparison](../analysis_plan.md)

### Is Russia–Ukraine viable, and when would you narrow it?

The network descriptions give pre-label common cohorts of 826{{res:network_description_russia_ukraine.common_cohort_accounts|0}} accounts for Russia–Ukraine and 3,177{{res:network_description_israel_palestine.common_cohort_accounts|0}} for Israel–Palestine. The Russia–Ukraine both-endpoints eligibility proxy has 3,928{{res:deciding_number_v0.topics.russia_ukraine.by_k.3.both_endpoints.all_targets.reply_and_repost|0}} targets with replies and reposts. G2 determines whether each topic qualifies. If both pass, Israel–Palestine is primary and Russia–Ukraine is a replication. If one passes, it becomes primary. If neither passes, the follow-only study on Israel–Palestine compares overlap on shared posts and tests low-overlap bridge concentration on held-out links. [Checkpoint brief](cp1_brief.md) · [Topic decision rules](../analysis_plan.md)

### How do you handle political labels under ethics and GDPR requirements?

Where GDPR applies, personal data revealing political opinions receive special protection, and pseudonymised records can still be personal data. We restrict access to texts, keys and account-level labels, share aggregates and invented examples, and retain a way to delete collected records. We ask the instructors which institutional review and legal basis apply before treating any collection or release as cleared. [Privacy plan](../analysis_plan.md) · [GDPR text](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32016R0679) · [UZH research guidance](https://www.rud.uzh.ch/en/angebot/datenschutzrecht/research.html)

### What makes an account a bridge, and could it simply be a high-degree account?

We rank accounts by distinct low-overlap, opposite-side partners on training links, keeping both directions and all layers of an unordered pair together in the split. On held-out links we compare the fraction of low-overlap crossing pairs retained after hypothetical removal with same-budget high-degree removals and random removals matched on side and training in- and out-degree. Recurrence requires targeted retention below the lower matched bound in both fold orders at the same budget. [Bridge design](../analysis_plan.md) · [Validation](../docs/task_reports/T8.md)

### What do you add to Conover and An’s Twitter studies?

Conover and colleagues compare retweets with mentions including replies, while An and colleagues already distinguish direct retweets, quotes and replies in partisan COVID debate. We combine a common Bluesky cohort with independently checked, proposition-specific labels, fixed-degree references and equal-weight comparisons on the same target posts. We also code the meaning of sampled reactions and test whether links through bridge accounts recur on held-out relations. The Twitter shares serve as historical benchmarks with different topics, periods and labelling schemes. [Benchmark design](../docs/benchmark_s2.md) · [Conover et al.](https://ojs.aaai.org/index.php/icwsm/article/view/14126) · [An et al.](https://sariyuce.com/papers/icwsm24.pdf)

### Can someone reproduce this without access to political labels or real posts?

The locked environment, seeds, configuration and fixture commands allow a clean-machine check of the code and byte comparison of synthetic result files and figures. `rebuild-check` checks the manifest inventory and file hashes, and `check-report` checks displayed estimates against their saved JSON values. Nicola owns the independent clean-machine rebuild and records any discrepancies. A full rebuild of the real estimates also requires authorised access to the frozen archive and private coding inputs. [Rebuild guide](../docs/REBUILD.md) · [Independent fresh-copy fixture runs](../docs/task_reports/T21.md)

## When a question needs unblinded results

“I don’t know yet whether [the proposed result holds]. We can show [the relevant aggregate join, eligibility or dry-run check] today. Once we record the blinded topic decision, we can answer with [the prespecified estimate and its denominator and uncertainty], subject to final validation.”
