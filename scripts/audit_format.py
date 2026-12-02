"""Report aggregate schema and reference counts for the first per-user archive files."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path, PurePosixPath
import tarfile

from wtad.records import classify_repeated_post_id

TARGET_FIELDS = ("reply_to", "quotes", "repost_from")


def sample(archive, limit):
    counts = Counter(dict.fromkeys(("repeated_rows_within_file", "exact_duplicates_of_first_in_file",
                                   "collisions_with_first_in_file", "extra_file_memberships_across_files"), 0))
    types = defaultdict(Counter)
    list_types = defaultdict(Counter)
    key_sets = Counter()
    seen = set()
    repeated_across = set()
    references = {key: Counter() for key in TARGET_FIELDS}
    minimum_date = maximum_date = None

    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            path = PurePosixPath(member.name)
            if not member.isfile() or path.parent != PurePosixPath("user_posts") or path.suffix != ".jsonl":
                continue
            counts["files"] += 1
            first_in_file = {}
            with tar.extractfile(member) as stream:
                for line in stream:
                    row = json.loads(line)
                    counts["rows"] += 1
                    counts["file_user_mismatches"] += row["user_id"] != int(path.stem)
                    key_sets[tuple(sorted(row))] += 1
                    for key, value in row.items():
                        types[key][type(value).__name__] += 1
                        if isinstance(value, list):
                            list_types[key].update(type(item).__name__ for item in value)

                    post_id = row["post_id"]
                    if post_id in first_in_file:
                        counts["repeated_rows_within_file"] += 1
                        kind = classify_repeated_post_id(first_in_file[post_id], row)
                        key = ("exact_duplicates_of_first_in_file" if kind == "exact_duplicate"
                               else "collisions_with_first_in_file")
                        counts[key] += 1
                    else:
                        first_in_file[post_id] = row
                        if post_id in seen:
                            counts["extra_file_memberships_across_files"] += 1
                            repeated_across.add(post_id)
                    seen.add(post_id)

                    date = row["date"]
                    minimum_date = date if minimum_date is None else min(minimum_date, date)
                    maximum_date = date if maximum_date is None else max(maximum_date, date)

                    for post_field, author_field in (("reply_to", "replied_author"),
                                                     ("quotes", "quoted_author"),
                                                     ("repost_from", "reposted_author")):
                        counts[f"incomplete_{post_field}"] += (row[post_field] is None) != (row[author_field] is None)
                    reply, quote, repost = (row[field] is not None for field in TARGET_FIELDS)
                    if repost:
                        counts["reposts"] += 1
                        counts["reposts_of_replies"] += reply
                        counts["reposts_of_quotes"] += quote
                        counts["reposts_of_dual_actions"] += reply and quote
                    else:
                        counts["authored"] += 1
                        counts["authored_plain"] += not (reply or quote)
                        counts["authored_replies"] += reply
                        counts["authored_quotes"] += quote
                        counts["authored_dual_actions"] += reply and quote
                    for key, targets in references.items():
                        value = row[key]
                        if value is not None:
                            targets[value] += 1
            if counts["files"] == limit:
                break

    return {
        "counts": counts,
        "distinct_post_ids": len(seen),
        "distinct_post_ids_in_multiple_files": len(repeated_across),
        "min_date": minimum_date,
        "max_date": maximum_date,
        "null_lang_share": (types["langs"]["NoneType"] / counts["rows"] if counts["rows"] else None),
        "schemas": [{"fields": len(keys), "rows": rows} for keys, rows in key_sets.items()],
        "field_types": types,
        "list_item_types": list_types,
        "references": {key: {
            "rows_with_id": targets.total(),
            "rows_with_id_seen": sum(count for post_id, count in targets.items() if post_id in seen),
            "distinct_ids": len(targets),
            "distinct_ids_seen": sum(post_id in seen for post_id in targets),
        } for key, targets in references.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    print(json.dumps(sample(args.archive, args.limit), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
