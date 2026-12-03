# CP1 instructor Q&A

### Research questions and interpretation

- **RQ1.** On the same Bluesky post, do replies connect people with opposing stances more often than reposts do? Quote is the secondary contrast.
- **RQ2.** How much of that gap reflects differences in the follow overlap of the pairs each layer reaches, and how much remains when pairs have comparable follow overlap?
- **RQ3.** Do the remaining low-overlap cross-stance links concentrate on a few accounts, tested on held-out pairs?

The headline uses the decomposition of pooled observations weighted equally per shared post. The pair-level decomposition explains the separate pooled gap. The follow snapshot is undated. A difference in crossing rates at comparable follow overlap is descriptive because influence, homophily and shared environments can leave the same trace. [Analysis plan](../analysis_plan.md) · [Lecture eleven, pages twenty to twenty-three](../../UZH_master_materials/UZH_modules/Network%20Science/materials/Session%2011/L11_Social_Networks_2026-handout.pdf)

### Why study Bluesky, and why use the Failla–Rossetti archive?

Bluesky lets us compare replies, quotes and reposts within one platform, with each reaction tied to a specific post. The pinned release supplies authored text and post-level references across the historical window, so the same target rule works across layers and the input can be verified against file hashes. The inference concerns eligible interactions in that release. [Data contract](../docs/data_contract.md) · [Publisher data paper](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0310330)

### Why not collect the historical sample from the live API?

A query today retrieves records still available when we ask, and the pilot used only the first page per sampled account. That makes it a limited check on retrieval and repost clocks, with coverage affected by deletion and account availability. The archive supplies the fixed population for the main analysis. Any further API sampling uses a separately frozen protocol. [Analysis plan](../analysis_plan.md) · [Timing audit](../scripts/api_timing_audit.py) · [AT Protocol repository spec](https://atproto.com/specs/repository)

### Why not use Jetstream if you want actual repost events?

Jetstream is an event stream with historical replay, but the event archive assessed in the project plan starts after our study window. A replay or repository snapshot is useful for a study of a covered period. It cannot supply the original action times for this earlier window. [Checkpoint brief](cp1_brief.md) · [Jetstream replay documentation](https://bsky.network/docs/jetstream-replay/)

### Is the release gap big enough to undermine your results?

The multiset comparison found 1,296,785{{res:release_gap.csv_reconciliation.csv_only|0}} CSV-only occurrences, or 0.849{{res:report_data_provenance.release_gap_csv_only_pct|3}}% of the CSV, and 99.35{{res:report_data_provenance.release_gap_absent_accounts_pct|2}}% of those omissions came from accounts with no valid archive posts. Loss is concentrated by account, and the missing accounts’ stances are unknown. The CSV lacks the post references and text needed to reconstruct topical ties or quantify lost matches to specific posts. [Release gap audit](../docs/release_gap.md)

### How will you handle survivorship and selective eligibility?

We restrict claims to observable archive interactions with recoverable targets, topical English target text and assignable stances. We’ll show losses by stage and check sensitivity by excluding accounts with known omissions from all layers together. Where a defensible ceiling exists, we’ll bound the effect of adding missing eligible ties to the fixed cohort, while acknowledging that missing accounts and posts may also change cohort membership. [Coverage sensitivities](../analysis_plan.md)

### What clock does a repost use, and what does that rule out?

The archive’s repost row carries the shared post’s creation time. It supports comparing recorded reactions to posts in the window, while weekly action counts use authored replies and quotes and the late-target sensitivity drops posts with the shortest opportunity to attract reactions. An API timing check needs the repost record’s timestamp and a resolved original post timestamp to estimate lag. A gap between record keys is a separate timing diagnostic. [Data contract](../docs/data_contract.md#clocks-text-and-action-precedence) · [Timing audit](../scripts/api_timing_audit.py)

### How do you make the layer denominators comparable?

We resolve replies to the immediate parent, quotes to the quoted post and reposts to the shared post, and apply the same strict English topic rule to the target. Repost classification takes precedence so inherited reply and quote fields don’t create extra actions. We form a fixed common cohort from the intersection of labelled endpoint sets across layers, then deduplicate directed reacting-account–author pairs within each layer and check sensitivity to counting events. [Data and cohort rules](../analysis_plan.md) · [Contrasts and counting units](../analysis_plan.md)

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

### Why blind both the coders and the topic decision?

Coders work independently without seeing model scores, network roles or each other’s judgments, and we save the original returns before discussion. That lets us measure agreement on the evidence without the network suggesting a label. For topic selection, the width projection uses the eligible network and predicted side totals with shuffled assignments, so the observed contrast cannot steer the choice. [Stance workflow](../analysis_plan.md) · [Blinded feasibility audit](../docs/audit_T18.md)

### What does G2 decide, and what would a pass still leave open?

G2 qualifies topics before outcome analysis using independent development agreement, grouped out-of-fold minority precision, predicted minority size in the common cohort and projected interval half-width. The labelled matched-post count sets how prominently we report the same-post estimate. A missing input leaves G2 pending, and a later held-out check still needs to verify minority labels and classifier precision before we make substantive claims. [Gate rules and topic branches](../analysis_plan.md) · [Audit](../docs/audit_T18.md)

### Doesn’t comparing reactions on the same post identify a causal effect?

It holds the observed target content and author fixed and compares the cross-side fraction of distinct reactors in each eligible layer. Reactors can differ across layers, and we don’t observe who saw a post or had a chance to respond. We average post-level gaps over posts with both eligible reaction types and resample authors as blocks, so the estimate describes that selected set. [Same-post comparison](../analysis_plan.md)

### Is Russia–Ukraine viable, and when would you narrow it?

The random-label dry runs use pre-label eligibility and show common-cohort proxies of 826{{res:dry_run_russia_ukraine.graph_sizes.common_cohort_accounts|0}} accounts for Russia–Ukraine and 3,177{{res:dry_run_israel_palestine.graph_sizes.common_cohort_accounts|0}} for Israel–Palestine. The Russia–Ukraine both-endpoints eligibility proxy has 3,928{{res:deciding_number_v0.topics.russia_ukraine.by_k.3.both_endpoints.all_targets.reply_and_repost|0}} targets with replies and reposts. If both topics pass, Israel–Palestine is primary and Russia–Ukraine is a replication. If one passes, it becomes primary. If neither passes, the follow-only study compares overlap on shared posts and tests low-overlap bridge concentration on held-out links. [Checkpoint brief](cp1_brief.md) · [Topic decision rules](../analysis_plan.md)

### How do you handle political labels under ethics and GDPR requirements?

Where GDPR applies, personal data revealing political opinions receive special protection, and pseudonymised records can still be personal data. We restrict access to texts, keys and account-level labels, share aggregates and invented examples, and retain a way to delete collected records. We ask the instructors which institutional review and legal basis apply before treating any collection or release as cleared. [Privacy plan](../analysis_plan.md) · [GDPR text](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32016R0679) · [UZH research guidance](https://www.rud.uzh.ch/en/angebot/datenschutzrecht/research.html)

### What makes an account a bridge, and could it simply be a high-degree account?

We rank accounts by distinct opposite-side partners on training links, keeping both directions and all layers of an unordered pair together in the split. On held-out links we compare how many crossing pairs survive hypothetical removal against same-budget high-degree removals and random removals matched on side and training degree. The recurrence claim concerns direct recorded contact and requires retention below the lower matched bound in both fold orders at the same budget. [Bridge design](../analysis_plan.md) · [Validation](../docs/task_reports/T8.md)

### What do you add to Conover and An’s Twitter studies?

Conover and colleagues compare retweets with mentions including replies, while An and colleagues already distinguish direct retweets, quotes and replies in partisan COVID debate. We combine a common Bluesky cohort with independently checked, proposition-specific labels, fixed-degree references and equal-weight comparisons on the same target posts. We also code the meaning of sampled reactions and test whether links through bridge accounts recur on held-out relations. The Twitter shares serve as historical benchmarks with different topics, periods and labelling schemes. [Benchmark design](../docs/benchmark_s2.md) · [Conover et al.](https://ojs.aaai.org/index.php/icwsm/article/view/14126) · [An et al.](https://sariyuce.com/papers/icwsm24.pdf)

### Can someone reproduce this without access to political labels or real posts?

The locked environment, seeds, configuration and fixture commands allow a clean-machine check of the code and byte comparison of synthetic result files and figures. `rebuild-check` checks the manifest inventory and file hashes, and `check-report` checks that displayed estimates resolve to their saved JSON values. Reproducing the real estimates also requires authorised access to the frozen archive and private coding inputs, plus a logged full rebuild. [Rebuild guide](../docs/REBUILD.md) · [Independent fresh-copy fixture runs](../docs/task_reports/T21.md)

## When a question needs unblinded results

“I don’t know yet whether [the proposed result holds]. We can show [the relevant aggregate join, eligibility or dry-run check] today. Once we record the blinded topic decision, we can answer with [the prespecified estimate and its denominator and uncertainty], subject to final validation.”
