"""Print the private development evidence duplicate count and share."""

import json

import duckdb

from wtad.config import load_paths
from wtad.pass2_text import TOPICS
from wtad.private_paths import coding_paths
from wtad.stance_sheets import EvidenceSource
from wtad.stance_workflow import _development_samples


def main():
    paths = load_paths()
    coding = coding_paths(paths)
    accounts, affected = set(), set()
    for topic in TOPICS:
        with duckdb.connect() as db:
            source = EvidenceSource(paths, topic, db)
            shown = {int(row["user"]): json.loads(row["evidence_ids"])
                     for _, rows in _development_samples(coding, topic, source.manifest_digest) for row in rows}
            accounts.update(shown)
            users = [user for user in source.users() if user.user in shown]
            for user, posts in source.posts(users):
                by_id = dict(posts)
                ids = shown.pop(user)
                if not by_id.keys() >= set(ids):
                    raise ValueError("Issued development evidence is missing from the linked archive.")
                texts = [by_id[post] for post in ids]
                if len(texts) != len(set(texts)):
                    affected.add(user)
            if shown:
                raise ValueError("Issued development evidence is missing from the linked archive.")
    print(json.dumps({"count": len(affected), "share": len(affected) / len(accounts) if accounts else None}))


if __name__ == "__main__":
    main()
