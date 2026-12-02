# CP1 walkthrough

<!-- Harry teaches back the blinded feasibility check added in the audit, alongside the project overview. The teammates teach back the network and coding designs led by Harry. -->

## Harry

We’re asking how people on Bluesky interact across a policy divide. Do they cross it more often in replies, quotes or reposts? What do people say in those cross-side replies and quotes? Do the same accounts connect the sides on links we set aside?

The Failla–Rossetti archive lets us link a reaction to the post it targets. The table shows what’s left after we check those links, filter the target posts and set aside material for measuring stance. Most interaction records that appeared only in the publisher’s CSV came from accounts absent from the post archive. Their stances are unknown.

For the topic decision, we’ll check whether independent coders can apply the stance rules and whether we have enough accounts on each side. To get a sense of precision, we’ll keep the network and the predicted size of each side fixed, shuffle the side assignments and see how wide the interval would typically be. The topic decision is still pending.

## Teammate on network comparisons

Our main comparison uses the same group of accounts for replies, quotes and reposts. In each layer, we count a connection from the person reacting to the author. Repeated reposts by the same account to the same author count as one connection, so each directed pair contributes once per layer.

Our reference networks shuffle who connects to whom while keeping each account’s incoming and outgoing degrees fixed. We’ll also compare reactions to the same post, which holds its text and author fixed. The comparison describes recorded reactions, and people still choose how to respond.

## Teammate on stance and conversation coding

We look for an account’s position on an immediate ceasefire in Gaza or continued international military assistance to Ukraine. Sympathy for Ukrainian civilians alone leaves the policy position unclear. Independent coders use posts set aside for stance, so the reactions counted in the network stay separate from the evidence used to assign sides.

We’ll read sampled replies and quotes to distinguish agreement, rebuttal and questions. We’ll also rank bridge accounts on one set of links and test whether they still connect the sides on a separate set. We’d like your guidance on the policy questions, what to do if a topic has too few accounts on one side, and what safeguards the course expects for using the archive.
