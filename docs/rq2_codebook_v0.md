# RQ2 conversation coding v0

Code the actor’s own text in relation to the immediate parent of a reply or the post embedded in a quote. Use the text on your sheet. Submit one position, one hostility judgment and one context judgment per row. Use `notes` for a brief reason when useful. Keep the sheets private and code independently before comparing decisions.

## `position`

| Value | Decision rule | Invented example |
| --- | --- | --- |
| `agreement/support` | Endorses, defends or adds a supporting reason for the target’s main point. | Parent “The clinic should open on Saturdays.” Reply “Yes, that would help people who work weekdays.” |
| `disagreement/rebuttal` | Rejects, disputes or corrects the target’s main point, including a rhetorical question that clearly communicates disagreement. | Parent “The clinic already opens on Saturdays.” Reply “It doesn’t. The posted hours say Monday to Friday.” |
| `information-seeking` | Asks a genuine question or requests clarification, a source or evidence as the main purpose. | Parent “The clinic’s hours are changing.” Reply “Could you share the new schedule?” |
| `other` | A discernible response with a different main purpose, such as sharing a related fact or redirecting the conversation. Use this also when a response explicitly balances support and objection with no dominant position. | Parent “The clinic should open on Saturdays.” Reply “The city also publishes a map of local clinics.” |
| `unclear` | The relation to the target is ambiguous, or the available text is too sparse to decide. | Missing quote target. Actor “Exactly that.” |

Code the main communicative act. A question asking for proof can be `information-seeking` if it is a genuine request, or `disagreement/rebuttal` if the wording clearly dismisses the claim. Treat bare quotations, ambiguous sarcasm and short reactions as `unclear` when their meaning depends on a guess. Code support or rebuttal toward the immediate target even if the wording refers to a broader debate. Make the judgment from the visible text and any context it establishes.

## `hostility`

- `yes` for clear contempt, personal or group-directed ridicule, insults, slurs, threats or dehumanization expressed or endorsed by the actor. Invented example “You’re a moron for saying that.”
- `no` when the actor’s text is interpretable and contains no clear hostility. Invented example “Your arithmetic is wrong. The total is 24.” Vigorous criticism of a claim and profanity used as emphasis can both be `no`.
- `unclear` when the actor’s tone, attribution or intent cannot be judged from the text. An unattributed hostile quotation can qualify. Code only the actor’s expression. A hostile parent and a civil response can yield `no`.

## `context_sufficient`

- `yes` if the supplied material gives enough context to judge the response’s position and hostility. A missing target can still qualify when the actor identifies the claim and states a clear response, as in “I agree with your proposal to open the clinic on Saturdays.”
- `no` if missing text, missing conversational context or an opaque reference prevents a supported judgment on either variable. A recovered parent can still qualify for `no` when it reads “See what I said earlier” and the actor responds “Exactly.” Code each of the other variables using the evidence available and choose `unclear` where needed.

`recovery_status` is prefilled. It records whether the immediate target’s text was recovered. `context_sufficient` is your judgment about the available material.

A reply counts as cross-side contact even if it rejects the post. Position and hostility describe the sampled event. Side assignment comes from the independent account-level stance workflow.
