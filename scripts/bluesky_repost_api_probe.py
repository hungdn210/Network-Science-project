"""Check historical repost timestamps in a bounded, independent Bluesky sample.

Usage: python bluesky_repost_api_probe.py --output results/bluesky_repost_api_probe.json

Sample 200 accounts from the published Quelle and Bovet DID frame. Read one
oldest-first repost page per account and write aggregate evidence. No Failla
IDs, account identifiers, or individual records are written to the output.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import random
import statistics
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


FRAME = "https://dataverse.harvard.edu/api/access/datafile/10709470?format=original"
ENDPOINT = "https://bsky.social/xrpc/com.atproto.repo.listRecords"
COLLECTION = "app.bsky.feed.repost"
START = datetime(2023, 2, 1, tzinfo=timezone.utc)
END = datetime(2024, 3, 19, tzinfo=timezone.utc)
SAMPLE_SIZE = 200
SEED = 20261129
PAGE_SIZE = 100
REQUESTS_PER_SECOND = 4
TID_ALPHABET = "234567abcdefghijklmnopqrstuvwxyz"


class DigestReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size):
        data = self.stream.read(size)
        self.digest.update(data)
        return data


def sample_accounts():
    rng = random.Random(SEED)
    sample = []
    frame_rows = 0
    source = Request(FRAME, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(source, timeout=35) as response:
        stream = DigestReader(response)
        with gzip.GzipFile(fileobj=stream) as compressed:
            for line in compressed:
                did = line.strip().decode("ascii")
                if not did.startswith("did:"):
                    continue
                frame_rows += 1
                if len(sample) < SAMPLE_SIZE:
                    sample.append(did)
                else:
                    index = rng.randrange(frame_rows)
                    if index < SAMPLE_SIZE:
                        sample[index] = did
    if len(set(sample)) != SAMPLE_SIZE:
        raise ValueError("The published frame did not yield 200 distinct DIDs.")
    return sample, frame_rows, stream.digest.hexdigest()


def parse_time(value):
    try:
        timestamp = datetime.fromisoformat(value)
        return timestamp if timestamp.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


def tid_time(uri):
    tid = uri.rsplit("/", 1)[-1]
    if len(tid) != 13:
        return None
    try:
        number = 0
        for char in tid:
            number = number * 32 + TID_ALPHABET.index(char)
        if number >= 2**63:
            return None
        return datetime.fromtimestamp((number >> 10) / 1_000_000, tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def probe_account(did):
    params = urlencode({
        "repo": did, "collection": COLLECTION, "limit": PAGE_SIZE, "reverse": "true",
    })
    start = time.monotonic()
    counts = Counter()
    timestamp_diffs = []
    approximate_lags = []
    try:
        with urlopen(f"{ENDPOINT}?{params}", timeout=12) as response:
            counts["http_200"] += 1
            body = response.read(250_000)
            counts["response_bytes"] += len(body)
        data = json.loads(body)
        records = data["records"]
        counts["accounts_with_records"] += bool(records)
        counts["empty_200"] += not records
        counts["cursor_present"] += bool(data.get("cursor"))
        counts["records_retrieved"] += len(records)
        for record in records:
            value = record["value"]
            created = parse_time(value.get("createdAt"))
            if created is None:
                counts["unparseable_createdAt"] += 1
                continue
            if not START <= created < END:
                continue
            counts["records_in_window"] += 1
            counts["dated_2023"] += created.year == 2023
            subject = value.get("subject", {}).get("uri", "")
            counts["window_with_subject"] += subject.startswith("at://")
            own_key_time = tid_time(record.get("uri", ""))
            source_key_time = tid_time(subject)
            if own_key_time is not None:
                timestamp_diffs.append(abs((created - own_key_time).total_seconds()))
                if source_key_time is not None:
                    approximate_lags.append((own_key_time - source_key_time).total_seconds())
        counts["accounts_with_window_records"] += counts["records_in_window"] > 0
    except HTTPError as exc:
        counts[f"http_{exc.code}"] += 1
    except (URLError, TimeoutError, OSError):
        counts["connection_error"] += 1
    except (KeyError, ValueError, TypeError):
        counts["malformed_response"] += 1
    return counts, timestamp_diffs, approximate_lags, time.monotonic() - start


def summarize(values):
    if not values:
        return {}
    ordered = sorted(values)
    return {
        "n": len(values),
        "median": statistics.median(values),
        "p95": ordered[int((len(values) - 1) * 0.95)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    sample, frame_rows, digest = sample_accounts()
    print(f"Sampled {len(sample)} accounts from {frame_rows:,} frame rows.", flush=True)
    start = time.monotonic()
    totals = Counter()
    diffs = []
    lags = []
    request_durations = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        requests = []
        for did in sample:
            requests.append(pool.submit(probe_account, did))
            time.sleep(1 / REQUESTS_PER_SECOND)
        for pending in requests:
            counts, abs_diffs, key_lags, seconds = pending.result()
            totals.update(counts)
            diffs.extend(abs_diffs)
            lags.extend(key_lags)
            request_durations.append(seconds)
    result = {
        "frame_file": FRAME,
        "frame_rows": frame_rows,
        "frame_sha256": digest,
        "sample_seed": SEED,
        "accounts_requested": len(sample),
        "start_inclusive": START.isoformat(),
        "end_exclusive": END.isoformat(),
        "collection": COLLECTION,
        "limit": PAGE_SIZE,
        "max_pages_per_account": 1,
        "ordering": "reverse=true",
        "target_start_rate_per_second": REQUESTS_PER_SECOND,
        "seconds_excluding_frame_download": round(time.monotonic() - start, 2),
        "request_seconds": summarize(request_durations),
        "counts": dict(sorted(totals.items())),
        "created_at_vs_repost_key_abs_seconds": summarize(diffs),
        "repost_key_minus_subject_key_seconds": summarize(lags),
        "negative_key_lag_count": sum(x < 0 for x in lags),
        "created_at_vs_key_delta_over_60_seconds": sum(x > 60 for x in diffs),
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
