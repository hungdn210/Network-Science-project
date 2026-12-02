"""Summarize the frozen, pseudonymised repost timing sample."""

import argparse
from datetime import datetime
from pathlib import Path

import numpy as np

from wtad.config import PROJECT_ROOT
from wtad.pass1_state import file_sha256, write_json
from wtad.results_manifest import generation_record
from wtad.submission import api_rows


def _time(row, field):
    value = row.get(field)
    return datetime.fromisoformat(value) if value else None


def _interval(values):
    if not values:
        return {"n": 0, "median_seconds": None, "p95_seconds": None}
    median, p95 = np.percentile(values, [50, 95])
    return {"n": len(values), "median_seconds": float(median), "p95_seconds": float(p95)}


def summarize(requests, records):
    accounts = {row["account_key"]: row.get("request_status") for row in requests}
    if len(accounts) != len(requests) or set(accounts.values()) - {"ok", "empty", "error"}:
        raise ValueError("Expected one request status per sampled account.")
    keys = {row.get("record_key") for row in records}
    if (not all(keys) or len(keys) != len(records) or any(accounts.get(row["account_key"]) != "ok"
            or row.get("layer") != "repost" or row.get("in_window") not in {"yes", "no"} for row in records)):
        raise ValueError("Record rows must identify unique reposts from successful requests with a window flag.")
    within = [row for row in records if row["in_window"] == "yes"]
    clock, key_lag, resolved_lag = [], [], []
    for row in within:
        event, event_key = (_time(row, name) for name in ("created_at_utc", "record_time_utc"))
        source, source_key = (_time(row, name) for name in ("subject_created_at_utc", "subject_time_utc"))
        if event is not None and event_key is not None:
            clock.append(abs((event - event_key).total_seconds()))
        if event_key is not None and source_key is not None:
            key_lag.append((event_key - source_key).total_seconds())
        if event is not None and source is not None:
            resolved_lag.append((event - source).total_seconds())
    resolved = sum(_time(row, "subject_created_at_utc") is not None for row in within)
    return {"sampled_accounts": len(accounts), "requests_by_status": {
                status: sum(value == status for value in accounts.values()) for status in ("ok", "empty", "error")},
            "retrieved_reposts": len(records), "in_window_reposts": len(within),
            "accounts_with_in_window_reposts": len({row["account_key"] for row in within}),
            "in_window_source_times_resolved": resolved,
            "source_time_resolution_share": resolved / len(within) if within else None,
            "absolute_record_clock_difference": _interval(clock), "record_key_gap": _interval(key_lag),
            "resolved_repost_lag": _interval(resolved_lag)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requests", type=Path)
    parser.add_argument("records", type=Path)
    args = parser.parse_args()
    try:
        audit = summarize(list(api_rows(args.requests, "requests")), list(api_rows(args.records, "records")))
        audit["generation"] = generation_record(PROJECT_ROOT, "python scripts/api_timing_audit.py REQUESTS RECORDS",
                                                requests_sha256=file_sha256(args.requests),
                                                records_sha256=file_sha256(args.records))
        path = PROJECT_ROOT / "results/api_timing_audit.json"
        path.parent.mkdir(exist_ok=True)
        write_json(path, audit)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"api-timing-audit: {error}\n")
    print("results/api_timing_audit.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
