"""Collect a frozen repost timing sample using the baseline probe's account draw."""

import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import json
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from bluesky_repost_api_probe import (
    COLLECTION, ENDPOINT, FRAME, PAGE_SIZE, REQUESTS_PER_SECOND, SEED, parse_time,
    sample_accounts, tid_time,
)


START = datetime(2023, 2, 17, tzinfo=timezone.utc)
END = datetime(2024, 3, 19, tzinfo=timezone.utc)
FRAME_SHA256 = "5a9e980ecee692ce4d8d4966eb7fb1f1d9d3203328f224c98a350e1ed96904b6"
POSTS_ENDPOINT = "https://public.api.bsky.app/xrpc/app.bsky.feed.getPosts"
REQUEST_COLUMNS = ("account_key", "request_status", "retrieved_at_utc")
RECORD_COLUMNS = (
    "account_key", "record_key", "subject_key", "layer", "in_window", "created_at_utc",
    "record_time_utc", "subject_time_utc", "subject_created_at_utc", "recovery_status",
)


def utc(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if value else ""


def pseudonym(secret, kind, value):
    return kind + "_" + hmac.digest(secret, f"{kind}:{value}".encode(), "sha256").hex()


def fetch(endpoint, params, field):
    query = urlencode(params, doseq=True)
    sleep(1 / REQUESTS_PER_SECOND)
    try:
        with urlopen(f"{endpoint}?{query}", timeout=20) as response:
            data = json.load(response)
        rows = data[field]
        if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
            return rows, bool(data.get("cursor")), None
    except HTTPError as error:
        return [], False, f"http_{error.code}"
    except (URLError, TimeoutError, OSError):
        return [], False, "connection_error"
    except (ValueError, TypeError, KeyError):
        pass
    return [], False, "invalid_response"


def capture_sample(accounts, secret):
    requests = []
    records = {}
    subjects = {}
    pages_with_cursor = 0
    request_errors = {}
    for did in accounts:
        account = pseudonym(secret, "account", did)
        rows, cursor, error = fetch(ENDPOINT, {"repo": did, "collection": COLLECTION, "limit": PAGE_SIZE,
                                               "reverse": "true"}, "records")
        pages_with_cursor += cursor
        status = "error" if error else "ok" if rows else "empty"
        if error:
            request_errors[error] = request_errors.get(error, 0) + 1
        requests.append((account, status, utc(datetime.now(timezone.utc))))
        for item in rows:
            uri = item.get("uri")
            value = item.get("value")
            if not isinstance(uri, str) or not uri.startswith(f"at://{did}/{COLLECTION}/"):
                continue
            if not isinstance(value, dict):
                continue
            created = parse_time(value.get("createdAt"))
            in_window = created is not None and START <= created < END
            reference = value.get("subject")
            subject = reference.get("uri", "") if isinstance(reference, dict) else ""
            subject = subject if isinstance(subject, str) and subject.startswith("at://") else ""
            record = pseudonym(secret, "record", uri)
            if record in records:
                continue
            records[record] = [account, record, pseudonym(secret, "subject", subject) if subject else "",
                               "repost", "yes" if in_window else "no", utc(created),
                               utc(tid_time(uri)), utc(tid_time(subject)), "", "missing"]
            if in_window and subject:
                cid = reference.get("cid")
                subjects.setdefault(subject, []).append((record, cid))

    source_request_errors = {}
    target_uris = sorted(subjects)
    for start in range(0, len(target_uris), 25):
        group = target_uris[start:start + 25]
        posts, _, error = fetch(POSTS_ENDPOINT, {"uris": group}, "posts")
        if error:
            source_request_errors[error] = source_request_errors.get(error, 0) + 1
        for post in posts:
            uri, value, cid = post.get("uri"), post.get("record"), post.get("cid")
            if not isinstance(uri, str) or uri not in subjects or not isinstance(value, dict):
                continue
            created = utc(parse_time(value.get("createdAt")))
            for record, expected_cid in subjects[uri]:
                if created and expected_cid and cid == expected_cid:
                    records[record][-2:] = [created, "recovered"]
    return requests, list(records.values()), {
        "repost_request_errors": request_errors, "source_request_errors": source_request_errors,
        "subject_uris_requested": len(subjects), "repost_pages_with_cursor": pages_with_cursor,
    }


def write_table(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)
    return sha256(path.read_bytes()).hexdigest()


def collect(directory):
    accounts, rows, digest = sample_accounts()
    if digest != FRAME_SHA256:
        raise ValueError("The sampled frame differs from the baseline frame checksum.")
    secret = token_bytes(32)
    requests, records, diagnostics = capture_sample(accounts, secret)
    with TemporaryDirectory(prefix="wtad-api-", dir=directory.parent) as temp:
        bundle = Path(temp) / "sample"
        bundle.mkdir()
        request_file = bundle / "random_baseline_requests.csv"
        record_file = bundle / "random_baseline_records.csv"
        hashes = {
            request_file.name: write_table(request_file, REQUEST_COLUMNS, requests),
            record_file.name: write_table(record_file, RECORD_COLUMNS, records),
        }
        (bundle / "local-pseudonym.key").write_bytes(secret)
        receipt = {
            "frame": FRAME, "frame_rows": rows, "frame_sha256": digest, "sample_seed": SEED,
            "repost_endpoint": ENDPOINT, "source_endpoint": POSTS_ENDPOINT, "accounts": len(accounts),
            "record_rows": len(records), "window_reposts": sum(row[4] == "yes" for row in records),
            "resolved_originals": sum(row[-1] == "recovered" for row in records),
            "window_start_inclusive": utc(START), "window_end_exclusive": utc(END),
            "max_pages_per_account": 1, "page_size": PAGE_SIZE, "reverse": True,
            "created_at_utc": utc(datetime.now(timezone.utc)), "sha256": hashes, **diagnostics,
        }
        (bundle / "collection_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n",
                                                        encoding="utf-8")
        bundle.rename(directory)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New private sample directory under the data root")
    args = parser.parse_args()
    directory = args.directory.resolve()
    workspace = Path(__file__).resolve().parents[1]
    if (not args.directory.is_absolute() or directory.is_relative_to(workspace)
            or directory.exists() or not directory.parent.is_dir()):
        parser.error("Use a new absolute directory outside the project folders, with an existing parent.")
    try:
        receipt = collect(directory)
    except (OSError, ValueError):
        parser.exit(1, "Collection failed. Check the data frame, private output location and network access.\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
