"""Build Nicola's comparison brief from the published aggregates."""

import argparse
from decimal import Decimal
import json
from pathlib import Path
from statistics import mean
import sys


PROJECT = Path(__file__).resolve().parents[1]
TOPICS = {"israel_palestine": "Israel–Palestine", "russia_ukraine": "Russia–Ukraine"}
CONTRASTS = (
    ("Reply − repost", "primary", None),
    ("Quote − repost", "secondary.quote_minus_repost", "quote_minus_repost"),
    ("Reply − quote", "secondary.reply_minus_quote", "reply_minus_quote"),
    ("Reply − repost, no direct follow", "tier_b", "tier_b"),
)
CHECKS = {
    "robustness.all_retained": "All accounts, also those missing from one of the three networks",
    "robustness.snapshot_window": "Posts closest in time to the follow data",
    "robustness.exclusive_reactors": "People who only replied or only reposted",
}
ROLES = {"senders": "Senders", "recipients": "Recipients", "both_roles": "Both ends"}
TOP = 1
ONE_PERCENT = Decimal("0.01")


def read_result(path):
    try:
        data = json.loads(path.read_bytes(), parse_float=Decimal)
    except (OSError, ValueError) as error:
        raise ValueError(f"Cannot read results/{path.name}. {error}") from None

    def get(key):
        value = data
        try:
            for part in key.split("."):
                value = value[int(part) if isinstance(value, list) else part]
        except (IndexError, KeyError, TypeError, ValueError):
            raise ValueError(f"Missing key '{key}' in results/{path.name}.") from None
        return value

    return get


def fmt(value, spec=".2f"):
    return "n/a" if value is None else format(value, spec).replace("-", "−")


def interval(values):
    return "n/a" if values is None else " to ".join(map(fmt, values))


def table(headers, rows):
    return "\n".join("| " + " | ".join(row) + " |" for row in (headers, ["---"] * len(headers), *rows))


def position(value, bounds):
    if value is None or bounds is None:
        return "n/a"
    return "inside" if bounds[0] <= value <= bounds[1] else "outside"


def sample_table(only, overlap):
    headers = ["Measure", *TOPICS.values()]
    if overlap:
        headers.append("In both")
    rows = []
    for label, key, shared in (
        ("Accounts", "common_cohort_accounts", "accounts"),
        ("Posts", "rq1.primary.posts", "posts"),
        ("Post authors", "rq1.primary.authors", "authors"),
    ):
        cells = [fmt(get(key), ",d") for get in only]
        if overlap:
            cells.append(fmt(overlap(f"intersection.{shared}"), ",d"))
        rows.append([label, *cells])
    return table(headers, rows)


def same_post(only, main_null, other_null):
    tables, changes, influence, main = [], [], [], []
    for topic, get, null, exploratory in zip(TOPICS, only, main_null, other_null, strict=True):
        rows, authors = [], []
        for label, key, null_key in CONTRASTS:
            rq = f"rq1.{key}"
            estimate = get(f"{rq}.estimate")
            bound = get(f"{rq}.author_bootstrap_pp.interval95")
            lookup = null if null_key is None else lambda field: exploratory(f"contrasts.{null_key}.{field}")
            observed, random_range = lookup("observed_gap"), lookup("null_interval_95")
            p = lookup("tail_probability")
            p = None if not lookup("validated") else p
            posts = fmt(get(f"{rq}.posts"), ",d")
            title = f"{label} (primary test)" if key == "primary" and topic == "israel_palestine" else label
            rows.append([title, posts, fmt(estimate), interval(bound), interval(random_range),
                         "< 0.01" if p is not None and p < ONE_PERCENT else fmt(p)])
            if observed is not None and estimate is not None:
                changes.append(abs(observed - estimate))
            removal = f"{rq}.leave_one_target_author_out"
            change = fmt(get(f"{removal}.max_absolute_change_pp"))
            removed = fmt(get(f"{removal}.posts_removed"), ",d")
            authors.append([change, removed])
            if key == "primary":
                main.append((posts, interval(bound), interval(random_range), position(observed, random_range),
                             change, removed, fmt(estimate)))
        tables.extend((f"### {TOPICS[topic]}", table(
            ["Comparison", "Posts", "Gap", "95% interval", "95% of random networks", "p"], rows)))
        influence.append(authors)
    return tables, fmt(max(changes, default=None)), influence, main


def all_accounts(results):
    rows = []
    for topic, name in TOPICS.items():
        path = results / f"follow_null_exploratory_all_{topic}.json"
        if not path.exists():
            return
        get = read_result(path)
        for label, key in (("Reply − repost", "reply_minus_repost"), ("Quote − repost", "quote_minus_repost"),
                           ("Reply − quote", "reply_minus_quote")):
            prefix = f"contrasts.{key}"
            p = get(f"{prefix}.tail_probability") if get(f"{prefix}.validated") else None
            rows.append([name, label, fmt(get(f"{prefix}.posts"), ",d"),
                         fmt(get(f"{prefix}.primary_reference.estimate")),
                         interval(get(f"{prefix}.primary_reference.author_bootstrap_pp.interval95")),
                         interval(get(f"{prefix}.null_interval_95")),
                         "< 0.01" if p is not None and p < ONE_PERCENT else fmt(p)])
    yield "### The same with all accounts"
    yield ("The two tables above keep only accounts that take part in all three reaction networks. This table keeps every "
           "account. Please look at both before you write about quotes. Many reposts come from less active accounts, and "
           "these are further from the author in any case.")
    yield table(["Topic", "Comparison", "Posts", "Gap", "95% interval", "95% of random networks", "p"], rows)


def checks(only, exploratory, influence):
    headers = ["Check", *(f"{topic} {cell}" for topic in TOPICS.values() for cell in ("posts", "gap", "95% interval"))]
    rows = []
    for label, keys, sources in (
        *((label, f"rq1.{key}", only) for key, label in CHECKS.items()),
        ("Post fixed effect, reply − repost", "rq1.post_fixed_effect", exploratory),
        ("Post fixed effect, quote − repost", "rq1_quote_minus_repost.post_fixed_effect", exploratory),
    ):
        cells = [cell for get in sources for cell in (
            fmt(get(f"{keys}.posts"), ",d"), fmt(get(f"{keys}.estimate")),
            interval(get(f"{keys}.author_bootstrap_pp.interval95")),
        )]
        rows.append([label, *cells])
    yield table(headers, rows)
    yield ("Each row changes one thing in the reply − repost comparison. The post fixed effect is also a same-post "
           "comparison, but posts with many reactions count more.\n\nThe next table leaves out one author at a time. "
           "It shows the biggest change in the gap, and how many posts that author has.")
    yield table(["Comparison", *(f"{topic} {cell}" for topic in TOPICS.values() for cell in ("change", "posts left out"))],
                [[label, *left, *right] for (label, _, _), left, right in zip(CONTRASTS, *influence, strict=True)])


def top_removals(get, prefix):
    for order, _ in enumerate(get(prefix)):
        path = f"{prefix}.{order}.removal_curve"
        for index, _ in enumerate(get(path)):
            row = f"{path}.{index}"
            if get(f"{row}.removed_percent") == TOP:
                yield row
                break
        else:
            raise ValueError(f"Missing top {TOP}% removal in '{path}'.")


def fold_loss(values):
    left, right = values
    if left is None or right is None:
        return " / ".join(fmt(value, ".0%") for value in values)
    average = fmt(mean(values), ".0%")
    return f"{average} ({fmt(left, '.0%')} / {fmt(right, '.0%')})" if abs(left - right) >= ONE_PERCENT else average


def bridges(only, exploratory):
    losses, concentration, matched_cells = [], [], []
    for get, extra in zip(only, exploratory, strict=True):
        main = list(top_removals(get, "rq2.low_overlap_bridges.fold_orders"))
        checks = list(top_removals(extra, "rq2.fold_orders"))
        cells = []
        for source, paths, key in (
            (get, main, "targeted_retained_share"), (extra, checks, "high_overlap.targeted_retained_share"),
            (get, main, "high_degree_retained_share"), (extra, checks, "high_overlap.high_degree_retained_share"),
            (get, main, "matched_random.mean"),
        ):
            values = [source(f"{path}.{key}") for path in paths]
            cells.append(fold_loss([None if value is None else 1 - value for value in values]))
        losses.append(cells)
        matched_cells.extend(get(f"{path}.matched_random.final_target_cells") for path in main)
        prefix = "rq2.concentration"
        budgets = [f"Top {fmt(percent, ',d')}%" for percent in get(f"{prefix}.top_percent")]
        inequality = []
        for role in ROLES:
            key = f"{prefix}.{role}"
            inequality.extend(fmt(share, ".0%") for share in get(f"{key}.top_share"))
            inequality.append(fmt(get(f"{key}.gini")))
        persistence = [fmt(extra(f"rq2.fold_orders.{i}.persistence.spearman")) for i, _ in enumerate(checks)]
        inequality.append(" / ".join(dict.fromkeys(persistence)))
        concentration.append((budgets, inequality))
    yield (
        "A **distant link** is a reaction between two people whose closeness is 50 or less. The other links are **close**. "
        "We find the **bridging accounts** (the accounts with the most distant partners) on one half of the pairs, and "
        "we test on the other half. Then we swap the halves and take the mean."
    )
    yield (
        f"The table shows how many links we lose when we remove {TOP}% of the accounts. Two values in brackets are the "
        "two halves, when they differ by a percentage point or more."
    )
    labels = ["Bridging accounts, distant", "Bridging accounts, close", "Most connected accounts, distant",
              "Most connected accounts, close", "Random accounts, distant"]
    yield table(["Accounts removed and links counted", *TOPICS.values()],
                [[label, *cells] for label, cells in zip(labels, zip(*losses, strict=True), strict=True)])
    if all(count == 1 for count in matched_cells):
        yield ("We wanted to compare with random accounts that have as many links as the bridging accounts. This was not "
               "possible, because too few other accounts have that many. So the random accounts are from the whole sample.")
    yield (
        "The next table shows how many of the distant links belong to the top accounts. **Gini** goes from 0 (all accounts "
        "have the same number) to 1 (one account has all). **Persistence** compares the two halves: do the accounts with a "
        "high share of distant partners in one half also have it in the other? 1 means the same order, 0 means no relation."
    )
    yield (
        "One account has one follow list, and this list is used in all its pairs. So persistence tells us about the "
        "position of an account. It does not show that the account tries to reach distant people."
    )
    budgets = concentration[0][0]
    if budgets != concentration[1][0]:
        raise ValueError("The topics have different concentration budgets in rq2.concentration.top_percent.")
    labels = [f"{role}, {measure}" for role in ROLES.values() for measure in (*budgets, "Gini")] + ["Persistence (Spearman)"]
    yield table(["Measure", *TOPICS.values()],
                [[label, *cells] for label, cells in zip(labels, zip(*(cells for _, cells in concentration), strict=True),
                                                       strict=True)])


def render(results):
    only, main_null, other_null, exploratory = (
        [read_result(results / f"follow_{kind}_{topic}.json") for topic in TOPICS]
        for kind in ("only", "null", "null_exploratory", "exploratory")
    )
    overlap_path = results / "topic_overlap.json"
    overlap = read_result(overlap_path) if overlap_path.exists() else None
    comparison, difference, influence, main = same_post(only, main_null, other_null)
    first, second = TOPICS.values()
    ip_posts, ip_interval, ip_range, ip_position, ip_change, ip_removed, ip_gap = main[0]
    ru_posts, ru_interval, ru_range, ru_position, ru_change, ru_removed, ru_gap = main[1]
    overlap_note = (f"The two samples overlap. {fmt(overlap('intersection.accounts'), ',d')} of the "
                    f"{fmt(only[1]('common_cohort_accounts'), ',d')} {second} accounts are also in the {first} sample, "
                    "so the second topic is not a fully independent test." if overlap else
                    "The two samples overlap, so the second topic is not a fully independent test. "
                    "The number of shared accounts is missing.")
    sections = [
        ("The two samples", [
            "We keep the accounts that take part in all three reaction networks of a topic. "
            "The posts are those with at least one reply and one repost that we can score.",
            sample_table(only, overlap),
            *([] if overlap else ["The overlap file `results/topic_overlap.json` is missing."]),
        ]),
        ("RQ1 on the same post", [
            "The **gap** is the main number. For example, reply − repost asks if the people who reply are closer to the "
            "author than the people who repost the same post. Closeness goes from 0 to 100. A negative gap means that "
            "the first group is further away.",
            "The **95% interval** shows how much the gap could change with other authors. The **random networks** keep "
            "the number of follows and followers of each account and shuffle the rest. If the gap is inside their range, "
            "the numbers of follows alone can produce it. **p** is the share of random networks that are at least as far "
            "from their average as the real gap. \"No direct follow\" keeps only people who do not follow the author and whom the "
            "author does not follow. Only the first row was planned with random networks. The others are exploratory.",
            *comparison,
            "To be compared with the random networks, the gap is computed in a slightly different way (pairs are ranked "
            f"within the sample only). This changes it by at most {difference} points.",
            *all_accounts(results),
        ]),
        ("RQ1 checks (reply − repost, unless the row says quote)", list(checks(only, exploratory, influence))),
        ("RQ2", list(bridges(only, exploratory))),
        ("Before you write: five things to keep in mind", [
            "\n".join(f"- {line}" for line in (
                f"{second} has fewer posts and wider 95% intervals. For reply − repost, it has {ru_posts} posts "
                f"and an interval of {ru_interval}. {first} has {ip_posts} posts and an interval of {ip_interval}. "
                "A wide interval with zero inside does not show that there is no gap.",
                f"For reply − repost, the random networks go from {ip_range} in {first}, and the gap is {ip_position}. They go from "
                f"{ru_range} in {second}, and the gap is {ru_position}. This does not show that the topics differ. "
                "We did not test the difference between topics.",
                f"Leaving out a single author moves the {second} reply − repost gap by {ru_change} points. "
                f"The full gap is {ru_gap} points, and that author has {ru_removed} of the posts. "
                f"In {first}, the biggest move is {ip_change} points "
                f"when leaving out {ip_removed} posts by one author.",
                overlap_note,
                f"Only reply − repost in {first} is the primary test. Its gap is {ip_gap} points. Quotes are exploratory.",
            )),
        ]),
        ("Where each number comes from", [
            "\n".join(f"- **Table {number}.** {source}" for number, source in enumerate((
                "`follow_only_*.json` uses `common_cohort_accounts` and `rq1.primary.{posts,authors}`. "
                "The shared counts use `topic_overlap.json` at `intersection.{accounts,posts,authors}`.",
                "`follow_only_*.json` uses `posts`, `authors`, `estimate` and `author_bootstrap_pp.interval95` "
                "under `rq1.{primary,secondary.*,tier_b}`. "
                "`follow_null_*.json` supplies the primary row's `observed_gap`, `null_mean`, `null_interval_95`, "
                "`validated` and `tail_probability`. Other rows use the same keys under `contrasts` in "
                "`follow_null_exploratory_*.json`. The table with all accounts uses "
                "`follow_null_exploratory_all_*.json`.",
                "`follow_only_*.json` uses `rq1.robustness.*` and each contrast's "
                "`leave_one_target_author_out`. Fixed effects use `follow_exploratory_*.json` at "
                "`{rq1,rq1_quote_minus_repost}.post_fixed_effect`.",
                "`follow_only_*.json` uses the retained shares and `matched_random.mean` in "
                "`rq2.low_overlap_bridges.fold_orders[].removal_curve` and `top_share` and `gini` in "
                "`rq2.concentration`. `follow_exploratory_*.json` uses `rq2.fold_orders[]` for "
                "`removal_curve[].high_overlap` and `persistence.spearman`.",
            ), start=1)),
        ]),
    ]
    blocks = [
        "# Israel–Palestine and Russia–Ukraine side by side",
        f"*For Nicola: the numbers for the comparison. Please read the last part, \"Before you write\", first.*\n\n{first} is our "
        f"main topic and {second} is the second one. A script takes all numbers from the files in `results/`, so please do not "
        "edit this page by hand.",
    ]
    for number, (title, content) in enumerate(sections, start=1):
        heading = f"## Table {number}. {title}" if number <= 4 else f"## {title}"
        blocks.extend((heading, *content))
    return ("\n\n".join(blocks) + "\n").encode("utf-8")


def main(argv=None, *, project=PROJECT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check that the brief matches the results")
    args = parser.parse_args(argv)
    output = project / "docs/topic_comparison.md"
    try:
        document = render(project / "results")
        if not args.check:
            output.write_bytes(document)
            return 0
        if output.is_file() and output.read_bytes() == document:
            return 0
        print("docs/topic_comparison.md differs from the generated brief.", file=sys.stderr)
    except (OSError, ValueError) as error:
        print(f"topic-comparison: {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
