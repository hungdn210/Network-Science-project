"""Draw an exact-size second coding sample across existing sample strata."""

from collections import defaultdict
from fractions import Fraction
from math import floor, lcm
from random import Random


def valid_share(share):
    return type(share) in (int, float) and 0 < share <= 1


def stratified_subset(rows, stratum_field, share, seed, *, priority_strata=None):
    """Return row indices and the private allocation, with marginal inclusion probabilities."""
    if not rows or not valid_share(share):
        raise ValueError("The second coding sample requires rows and a share in (0, 1]")
    strata = defaultdict(list)
    for index, row in enumerate(rows):
        strata[row[stratum_field]].append(index)

    share_fraction = Fraction(str(share))
    target = max(1, floor(len(rows) * share_fraction + Fraction(1, 2)))
    metadata = {"share": share, "seed": seed}
    if priority_strata is None:
        quota = {name: len(indices) * share_fraction for name, indices in strata.items()}
    else:
        priority_size = sum(len(indices) for name, indices in strata.items() if name in priority_strata)
        overflow = priority_size > target
        metadata["priority_overflow"] = overflow
        if overflow:
            priority_share, other_share = Fraction(target, priority_size), 0
        else:
            remaining = len(rows) - priority_size
            priority_share = 1
            other_share = Fraction(target - priority_size, remaining) if remaining else 0
        quota = {name: len(indices) * (priority_share if name in priority_strata else other_share)
                 for name, indices in strata.items()}
    base = {name: floor(size) for name, size in quota.items()}
    residual = {name: size - base[name] for name, size in quota.items() if size != base[name]}
    extras = target - sum(base.values())
    residual_total = sum(residual.values())
    if extras < residual_total:
        residual = {name: part * extras / residual_total for name, part in residual.items()}
    elif extras > residual_total:
        # Spread upward rounding over the unused fraction of each fractional quota.
        adjustment = (extras - residual_total) / (len(residual) - residual_total)
        residual = {name: part + (1 - part) * adjustment for name, part in residual.items()}

    rng = Random(seed)
    order = sorted(strata)
    rng.shuffle(order)
    denominator = lcm(*(part.denominator for part in residual.values()))
    cumulative = Fraction(rng.randrange(denominator), denominator)
    selected, summary = [], {}
    for name in order:
        part = residual.get(name, 0)
        drawn = base[name] + floor(cumulative + part) - floor(cumulative)
        cumulative += part
        indices = strata[name]
        selected.extend(rng.sample(indices, drawn))
        summary[name] = {"population": len(indices), "drawn": drawn,
                         "inclusion_probability": float((base[name] + part) / len(indices))}
    if priority_strata is None and any(item["inclusion_probability"] == 0 for item in summary.values()):
        raise ValueError("The second coding share gives a stratum zero inclusion probability")
    return sorted(selected), metadata | {"strata": summary}
