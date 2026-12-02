"""Directed mixing, fixed-cohort induction and same-post estimators."""

from collections import Counter, defaultdict
from dataclasses import dataclass

LAYERS = ("repost", "reply", "quote")
CONTRASTS = (("reply", "repost"), ("quote", "repost"), ("reply", "quote"))
SIDES = ("A", "B")
EXCLUDED_SIDES = ("mixed", "neutral", "insufficient", "missing")


@dataclass(frozen=True, slots=True)
class Interaction:
    actor: int
    target: int
    layer: str
    post: int | None


def contrast_name(left, right):
    return f"{left}_minus_{right}"


def share(numerator, denominator):
    return numerator / denominator if denominator else None


def difference(left, right):
    return left - right if left is not None and right is not None else None


def prepare_inputs(interactions, stance, *, layers=LAYERS):
    """Read row mappings from the Pass 2 interaction and stance interfaces."""
    labels = {}
    for row in stance:
        user, side = row["user"], row["side"]
        if user is None:
            raise ValueError("Stance rows require a user ID")
        if side not in (*SIDES, *EXCLUDED_SIDES[:-1]):
            raise ValueError(f"Unknown stance label: {side!r}")
        if user in labels:
            raise ValueError(f"Duplicate stance row for user {user}")
        labels[user] = side

    eligible = {layer: [] for layer in layers}
    events = Counter()
    self_edges = Counter()
    dropped_events = Counter()
    endpoints = {layer: {role: Counter() for role in ("actor", "target")} for layer in layers}
    accounts = {layer: defaultdict(set) for layer in layers}
    for row in interactions:
        actor, target = row["actor"], row["target_author"]
        layer, post = row["layer"], row["target_post_id"]
        if layer not in eligible:
            raise ValueError(f"Unknown interaction layer: {layer!r}")
        events[layer] += 1
        actor_side, target_side = labels.get(actor, "missing"), labels.get(target, "missing")
        for role, node, side in (("actor", actor, actor_side), ("target", target, target_side)):
            if side in EXCLUDED_SIDES:
                endpoints[layer][role][side] += 1
                if node is not None:
                    accounts[layer][side].add(node)
        if actor_side not in SIDES or target_side not in SIDES:
            dropped_events[layer] += 1
        elif actor == target:
            self_edges[layer] += 1
        else:
            eligible[layer].append(Interaction(actor, target, layer, post))

    attrition = {
        layer: {
            "input_events": events[layer],
            "events_dropped_for_labels": dropped_events[layer],
            "labelled_self_events_dropped": self_edges[layer],
            "eligible_events": len(eligible[layer]),
            "excluded_labels": {
                side: {
                    "actor_endpoints": endpoints[layer]["actor"][side],
                    "target_endpoints": endpoints[layer]["target"][side],
                    "distinct_accounts": len(accounts[layer][side]),
                }
                for side in EXCLUDED_SIDES
            },
        }
        for layer in layers
    }
    return eligible, {user: side for user, side in labels.items() if side in SIDES}, attrition


def cohort_variants(eligible):
    """Intersect participants once on eligible edges, before inducing any layers."""
    participants = {
        layer: {node for edge in eligible[layer] for node in (edge.actor, edge.target)}
        for layer in LAYERS
    }
    common = set.intersection(*participants.values())
    union = set.union(*participants.values())
    return {
        "common": dict.fromkeys(LAYERS, common),
        "union": dict.fromkeys(LAYERS, union),
        "layer_specific": participants,
    }


def induce(eligible, cohort):
    return {
        layer: [edge for edge in eligible[layer]
                if edge.actor in cohort[layer] and edge.target in cohort[layer]]
        for layer in LAYERS
    }


def distinct_pairs(edges):
    return {(edge.actor, edge.target) for edge in edges}


def directed_mixing(pairs, labels):
    """Return cell counts, row percentages and crossing shares for supplied units."""
    counts = Counter((labels[actor], labels[target]) for actor, target in pairs)
    rows = {a: sum(counts[a, b] for b in SIDES) for a in SIDES}
    total = sum(rows.values())
    return {
        "counts": {a: {b: counts[a, b] for b in SIDES} for a in SIDES},
        "row_percentages": {
            a: {b: 100 * counts[a, b] / rows[a] if rows[a] else None for b in SIDES}
            for a in SIDES
        },
        "total": total,
        "crossing": counts["A", "B"] + counts["B", "A"],
        "cross_share": share(counts["A", "B"] + counts["B", "A"], total),
        "directional_shares": {
            a + b: {
                "numerator": counts[a, b],
                "sender_side_denominator": rows[a],
                "share_of_sender_side": share(counts[a, b], rows[a]),
                "share_of_all": share(counts[a, b], total),
            }
            for a, b in (("A", "B"), ("B", "A"))
        },
    }


def cohort_report(eligible, induced, cohort, variants, labels, *, include_account_ids=True):
    """Record exclusions and loss of activity after inducing a cohort."""
    result = {}
    for layer in LAYERS:
        edges = induced[layer]
        members = cohort[layer]
        before = variants["layer_specific"][layer]
        outside = before - members
        senders = {edge.actor for edge in edges}
        recipients = {edge.target for edge in edges}
        inactive = (before & members) - (senders | recipients)
        pairs = distinct_pairs(edges)
        directions = {}
        for a, b in (("A", "B"), ("B", "A")):
            arcs = [(actor, target) for actor, target in pairs if labels[actor] == a and labels[target] == b]
            directions[a + b] = {
                "active_senders": len({actor for actor, _ in arcs}),
                "active_recipients": len({target for _, target in arcs}),
            }
        result[layer] = {
            "cohort_accounts": len(members),
            "active_senders": len(senders),
            "active_recipients": len(recipients),
            "active_in_both_roles": len(senders & recipients),
            "cross_direction_activity": directions,
            "events_removed": len(eligible[layer]) - len(edges),
            "pairs_removed": len(distinct_pairs(eligible[layer])) - len(pairs),
            "pairs": directed_mixing(pairs, labels),
            "events": directed_mixing(((edge.actor, edge.target) for edge in edges), labels),
        }
        for name, accounts in (
            ("accounts_outside_cohort", outside),
            ("original_layer_accounts_inactive_after_induction", inactive),
            ("union_accounts_outside_cohort", variants["union"][layer] - members),
        ):
            result[layer][name] = sorted(accounts) if include_account_ids else len(accounts)
    return result


def post_reactions(by_layer):
    """Collect distinct actors per post/layer and check each post has one author."""
    authors = {}
    actors = defaultdict(lambda: defaultdict(set))
    for layer in LAYERS:
        for edge in by_layer[layer]:
            if edge.post is None:
                raise ValueError("Eligible interactions require a target post ID")
            if authors.setdefault(edge.post, edge.target) != edge.target:
                raise ValueError(f"Conflicting authors for post {edge.post}")
            actors[edge.post][layer].add(edge.actor)
    return authors, actors


def _layer_share(crossing, total):
    return {"crossing": crossing, "total": total, "share": share(crossing, total)}


def _ladder_step(left, right, left_share, right_share):
    return {
        "layers": {left: left_share, right: right_share},
        "difference": difference(left_share["share"], right_share["share"]),
    }


def _post_ladder(by_layer, authors, actors, counts, pair_count):
    pair_sets = {layer: distinct_pairs(by_layer[layer]) for layer in LAYERS}
    all_layer_posts = {layer: [post for post in counts if layer in counts[post]] for layer in LAYERS}
    three = [post for post, reactions in counts.items() if len(reactions) == len(LAYERS)]
    ladders, differences = {}, {}
    for scope, posts in (("pairwise", list(counts)), ("all_three", three)):
        ladders[scope], differences[scope] = {}, {}
        for left, right in CONTRASTS:
            key = contrast_name(left, right)
            matched = [post for post in posts if left in counts[post] and right in counts[post]]
            within = [post for post in matched if counts[post][left][1] and counts[post][right][1]]
            steps = {}
            pairs, all_counts, matched_counts, means = {}, {}, {}, {}
            for layer in (left, right):
                arcs = pair_sets[layer] if scope == "pairwise" else {
                    (actor, authors[post]) for post in posts for actor in actors[post][layer]
                }
                pairs[layer] = _layer_share(*pair_count(arcs))
                for table, subset in ((all_counts, posts), (matched_counts, matched)):
                    values = [counts[post][layer] for post in subset if layer in counts[post]]
                    table[layer] = _layer_share(sum(cross for cross, _ in values),
                                                sum(total for _, total in values))
                means[layer] = sum(share(*counts[post][layer]) for post in within)
            post_differences = [
                (authors[post], share(*counts[post][left]) - share(*counts[post][right]))
                for post in within
            ]
            for name, table in (("actor_author_pairs", pairs),
                                ("actor_once_per_post", all_counts),
                                ("actor_once_per_shared_post", matched_counts)):
                steps[name] = _ladder_step(left, right, table[left], table[right])
            steps["equal_weight_within_post"] = {
                "layers": {layer: share(total, len(within)) for layer, total in means.items()},
                "weighted_totals": {layer: _layer_share(total, len(within)) for layer, total in means.items()},
                "difference": share(sum(value for _, value in post_differences), len(within)),
            }
            available = {layer: [post for post in posts if layer in counts[post]] for layer in (left, right)}
            ladders[scope][key] = {
                "eligible_posts": {layer: len(frame) for layer, frame in available.items()},
                "matched_posts": len(matched),
                "within_post_denominator": len(within),
                "matching_coverage": {layer: {
                    "available_posts": len(all_layer_posts[layer]),
                    "available_authors": len({authors[post] for post in all_layer_posts[layer]}),
                    "available_actors": len({a for post in all_layer_posts[layer] for a in actors[post][layer]}),
                    "matched_authors": len({authors[post] for post in matched}),
                    "matched_actors": len({a for post in matched for a in actors[post][layer]}),
                    "posts_lost": len(all_layer_posts[layer]) - len(matched),
                } for layer in available},
                "estimates": steps,
            }
            differences[scope][key] = post_differences
    return ladders, differences


def same_post_ladders(by_layer, labels, *, direction=None):
    """Return four ladder steps and matched post differences for the specified denominator."""
    authors, actors = post_reactions(by_layer)

    def count(arcs):
        within = crossing = 0
        for actor, target in arcs:
            if direction is None or labels[actor] == direction[0]:
                within += 1
                crossing += labels[actor] != labels[target]
        return crossing, within

    counts = {post: {layer: count((actor, authors[post]) for actor in users)
                     for layer, users in reactions.items()} for post, reactions in actors.items()}
    return _post_ladder(by_layer, authors, actors, counts, count)
