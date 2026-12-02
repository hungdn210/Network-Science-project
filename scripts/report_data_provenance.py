"""Regenerate the report's archive provenance from the frozen verification receipt."""

import argparse
from datetime import date
from hashlib import sha256
from pathlib import Path
import tomllib

from wtad.config import PROJECT_ROOT, load_project
from wtad.pass1_state import file_sha256, read_json, write_json
from wtad.results_manifest import generation_record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path, help="Original frozen Failla v3 verification receipt")
    args = parser.parse_args()
    root = PROJECT_ROOT
    path = root / "results/release_gap.json"
    try:
        release = read_json(args.receipt)
        files = list(release["files"].values())
        if not files or any(row["status"] != "verified" or not row["publisher_md5"] or not row["sha256"] for row in files):
            raise ValueError("The freeze receipt must cover verified files.")
        freeze, = {date.fromisoformat(row["verified_at_utc"][:10]) for row in files}
        with (root / "config/pass1.toml").open("rb") as stream:
            archive = tomllib.load(stream)["archive"]
        gap = read_json(path)
        counts = gap["csv_reconciliation"]
        dates = {"freeze": freeze, "start": archive["start_date"], "end": archive["end_date"],
                 "event": load_project(root)["archive"]["event_date"]}
        payload = {
            "release_version": int(release["version"].removeprefix("v")),
            "dates": {key: {"year": day.year, "month": day.month, "day": day.day} for key, day in dates.items()},
            "verified_files": len(files), "verified_bytes": sum(row["bytes"] for row in files),
            "local_sha_bits": sha256().digest_size * 8,
            "release_gap_csv_only_pct": 100 * counts["csv_only"] / counts["csv"],
            "release_gap_absent_accounts_pct": 100 * gap["accounts"]["missing_rows_absent_users"] / counts["csv_only"],
            "generation": generation_record(root, "python scripts/report_data_provenance.py <frozen-receipt>",
                                            config_names=("pass1.toml", "project.toml"),
                                            freeze_receipt_sha256=file_sha256(args.receipt),
                                            release_gap_sha256=file_sha256(path)),
        }
        write_json(path.with_name("report_data_provenance.json"), payload)
    except (OSError, KeyError, ValueError, ArithmeticError) as error:
        parser.exit(1, f"report-data-provenance: {error}\n")
    print("results/report_data_provenance.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
