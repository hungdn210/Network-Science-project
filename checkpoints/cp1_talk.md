# CP1 walkthrough

<!-- Harry presents the project overview and blinded feasibility check. Claudio and Nicola present the network and coding designs led by Harry. -->

## Harry

- **RQ1.** On the same Bluesky post, do replies connect people with opposing stances more often than reposts do? Quote is the secondary contrast.
- **RQ2.** How much of that gap reflects differences in the follow overlap of the pairs each layer reaches, and how much remains when pairs have comparable follow overlap?
- **RQ3.** Do the remaining low-overlap cross-stance links concentrate on a few accounts, tested on held-out pairs?

The Failla–Rossetti archive lets us link a reaction to the post it targets. The table shows what’s left after we check those links, filter the target posts and set aside material for measuring stance. Most interaction records that appeared only in the publisher’s CSV came from accounts absent from the post archive. Their stances are unknown.

The blinded gate checks whether independent coders can apply the stance rules and whether the network supplies enough evidence. If both topics pass, Israel–Palestine is primary and Russia–Ukraine replicates it. If one passes, we use that topic. If neither passes, we compare follow overlap on the same post and test low-overlap bridges without stance. We freeze the design Monday evening, before Tuesday’s gate.

## Claudio on network comparisons

Our headline gives every shared post equal weight in each layer, then pools the weighted reactors for the decomposition. The separate pooled estimate counts each directed pair once per layer.

Our reference networks shuffle who connects to whom while keeping each account’s incoming and outgoing degrees fixed. We’ll also compare reactions to the same post, which holds its text and author fixed. The comparison describes recorded reactions, and people still choose how to respond.

We compare the number of shared followees among pairs with similar list sizes and check whether heavily followed accounts drive the pattern. Kitagawa describes the observed gap and the difference in crossing rates at comparable follow overlap. The snapshot is undated. Influence, homophily and shared environments can leave the same pattern. [Lecture eleven, pages twenty to twenty-three](../../UZH_master_materials/UZH_modules/Network%20Science/materials/Session%2011/L11_Social_Networks_2026-handout.pdf)

## Nicola on stance and conversation coding

We look for an account’s position on an immediate ceasefire in Gaza or continued international military assistance to Ukraine. Sympathy for Ukrainian civilians alone leaves the policy position unclear. Independent coders use posts set aside for stance, so the reactions counted in the network stay separate from the evidence used to assign sides.

Claudio and I independently code the full pilot and development reliability sets. I also code development training and the descriptive topicality audit. Harry reviews the hand traces. For final stance validation and the replies and quotes we read for RQ2, I code all the sampled rows and Claudio independently codes a stratified half. We’ll rank bridge accounts by low-overlap partners on one set of links and test concentration on a separate set. We welcome feedback on how clearly the design distinguishes the two estimands and their limitations.
