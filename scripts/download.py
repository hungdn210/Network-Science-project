"""Download or verify the pinned Failla and Rossetti Bluesky v3 release."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
from urllib.request import urlopen
from uuid import uuid4

RECORD = "https://zenodo.org/records/14669616"
API = "https://zenodo.org/api/records/14669616"
DOI = "10.5281/zenodo.14669616"
PUBLISHER_FIELDS = ("license", "publication_date", "publisher_metadata_checked_at_utc")
RELEASE_FILES = {
    "feed_bookmarks.csv": (552770, "f679203886cca70d4a0395e8d3840070"),
    "feed_posts.tar.gz": (16401404, "96f666138008f116d8c4bb8ef8d68942"),
    "scripts.tar.gz": (17207, "83401fe2329cd80ca0b20ec0dcfd10dd"),
    "feed_posts_likes.tar.gz": (35419687, "499b99ae97e284240285f0d26e30d8cf"),
    "followers.csv.gz": (491322037, "33eb37998142681ab0a993765c18b5cb"),
    "graphs.tar.gz": (891197144, "1ebb65d3ae4ebebfb545d37f09f7eecd"),
    "interactions.csv.gz": (1042660483, "81ad8051a45c001445ac796bf57d4dbb"),
    "user_posts.tar.gz": (19479535201, "a8ea3b82b9c85485077fde935ddf1161"),
}
MIB = 1024**2
FIRST_SEGMENT = 64 * MIB
NEXT_SEGMENT = 192 * MIB


class IntegrityError(ValueError):
    """File bytes or release metadata disagree with the expected values."""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def segment_bounds(size):
    """Yield contiguous inclusive HTTP ranges, including the final short range."""
    starts = [0, *range(FIRST_SEGMENT, size, NEXT_SEGMENT)]
    return [(start, stop - 1) for start, stop in zip(starts, [*starts[1:], size])]


def reusable_segment(path, first, last):
    return path.is_file() and path.stat().st_size == last - first + 1


def request_segment(curl, name, size, first, last, target):
    partial = target.with_suffix(".part")
    expected_range = f"bytes {first}-{last}/{size}"
    urls = (f"{RECORD}/files/{name}", f"{API}/files/{name}/content")
    try:
        for attempt in range(5):
            run = subprocess.run(
                [
                    curl, "--silent", "--show-error", "--fail", "--location",
                    "--connect-timeout", "20", "--max-time", "600", "--speed-time", "45",
                    "--speed-limit", "16384", "--range", f"{first}-{last}", "--max-filesize",
                    str(last - first + 1), "--dump-header", "-", "--output", str(partial),
                    urls[attempt % len(urls)],
                ],
                capture_output=True,
            )
            headers = run.stdout.decode("iso-8859-1")
            final = re.split(r"(?m)(?=^HTTP/\S+\s+\d+)", headers)[-1]
            status = re.findall(r"^HTTP/\S+\s+(\d+)", final)
            ranges = re.findall(r"^Content-Range:[ \t]*([^\r\n]+)", final, re.I | re.M)
            if (run.returncode == 0 and status == ["206"]
                    and [value.strip() for value in ranges] == [expected_range]
                    and reusable_segment(partial, first, last)):
                partial.replace(target)
                return
            detail = run.stderr.decode(errors="replace").strip()
            print(f"{name} bytes {first}-{last}, attempt {attempt + 1}: "
                  f"{detail or f'unexpected response ({status}, {ranges})'}", flush=True)
            if attempt < 4:
                time.sleep(65 if status == ["429"] else 2 ** (attempt + 1))
        raise OSError(f"Zenodo download failed for {name} bytes {first}-{last}")
    finally:
        partial.unlink(missing_ok=True)


def verify_file(path, name, reference):
    md5 = hashlib.md5(usedforsecurity=False)
    sha256 = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while block := stream.read(8 * MIB):
            size += len(block)
            md5.update(block)
            sha256.update(block)
    expected_size, expected_md5 = RELEASE_FILES[name]
    if (size, md5.hexdigest()) != (expected_size, expected_md5):
        raise IntegrityError(f"got {size:,} bytes and MD5 {md5.hexdigest()}, expected "
                             f"{expected_size:,} bytes and MD5 {expected_md5}")
    digest = sha256.hexdigest()
    if name in reference and digest != reference[name]:
        raise IntegrityError(f"disk SHA-256 {digest} differs from manifest SHA-256 {reference[name]}")
    return digest


def quarantine(paths):
    """Rename suspect files so their canonical names can be used on the next run."""
    suffix = uuid4().hex
    for path in paths:
        if path.exists():
            marked = path.with_name(f"{path.name}.{suffix}.quarantined")
            path.rename(marked)
            print(f"Quarantined {path.name} as {marked.name}", flush=True)


def download_file(path, curl, workers, reference):
    staging = path.parent / ".segments"
    staging.mkdir(exist_ok=True)
    size, _ = RELEASE_FILES[path.name]
    parts = [
        (first, last, staging / f"{path.name}.{first}.segment")
        for first, last in segment_bounds(size)
    ]
    pending = [(first, last, part) for first, last, part in parts
               if not reusable_segment(part, first, last)]
    needed = size + sum(last - first + 1 for first, last, _ in pending)
    if shutil.disk_usage(path.parent).free < needed:
        raise OSError(f"Need {needed:,} free bytes for remaining segments and assembly")
    print(f"{path.name}: reusing {len(parts) - len(pending)}/{len(parts)} segments", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(request_segment, curl, path.name, size, first, last, part)
                   for first, last, part in pending]
        for future in futures:
            future.result()

    assembled = staging / f"{path.name}.assembling"
    segments = [part for _, _, part in parts]
    with assembled.open("wb") as output:
        for part in segments:
            with part.open("rb") as stream:
                shutil.copyfileobj(stream, output, length=8 * MIB)
    try:
        verify_file(assembled, path.name, reference)
    except IntegrityError:
        print(f"{path.name}: assembled bytes failed verification. Run again for fresh segments.",
              flush=True)
        quarantine([assembled, *segments])
        raise
    assembled.replace(path)
    for part in segments:
        part.unlink()


def check_publisher():
    with urlopen(API, timeout=45) as response:
        record = json.load(response)
    files = record["files"]
    published = {item["key"]: (item["size"], item["checksum"]) for item in files}
    expected = {name: (size, f"md5:{md5}") for name, (size, md5) in RELEASE_FILES.items()}
    differences = sorted(name for name in published.keys() | expected.keys()
                         if published.get(name) != expected.get(name))
    if len(files) != len(published) or differences or record.get("doi") != DOI:
        raise IntegrityError(f"Zenodo record differs from pinned v3 (DOI, file list, sizes or MD5). "
                             f"Differing file entries: {', '.join(differences) or 'none'}")
    metadata = record["metadata"]
    fields = {
        "license": metadata.get("license"),
        "publication_date": metadata["publication_date"],
        "publisher_metadata_checked_at_utc": utc_now(),
    }
    print(f"Publisher OK: {len(expected)} pinned file entries; "
          f"publication_date={fields['publication_date']}; license={json.dumps(fields['license'])}; "
          f"checked_at_utc={fields['publisher_metadata_checked_at_utc']}", flush=True)
    return fields


def load_reference(path):
    with path.open(encoding="utf-8") as stream:
        inventory = json.load(stream)
    entries = inventory["files"]
    if inventory.get("doi") != DOI or entries.keys() != RELEASE_FILES.keys():
        raise IntegrityError(f"{path.name}: manifest DOI or file list differs from pinned v3")
    digests = {}
    for name, (size, md5) in RELEASE_FILES.items():
        entry = entries[name]
        if (entry.get("bytes"), entry.get("publisher_md5")) != (size, md5):
            raise IntegrityError(f"{path.name}: manifest size or MD5 differs from pinned v3 for {name}")
        digest = entry.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise IntegrityError(f"{path.name}: missing or invalid manifest SHA-256 for {name}")
        digests[name] = digest
    print(f"Reference manifest loaded: {len(digests)} SHA-256 digests", flush=True)
    publisher = {key: inventory[key] for key in PUBLISHER_FIELDS if key in inventory}
    return digests, publisher


def save_manifest(path, manifest):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(manifest, stream, indent=2)
            stream.write("\n")
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def run(args):
    destination = args.destination.resolve()
    default_manifest = destination / "manifest.json"
    output = args.manifest.resolve() if args.manifest else None
    if args.verify_only and output and output.is_relative_to(destination):
        raise ValueError("In verify-only mode, use a manifest output path outside the release directory")
    if not args.verify_only and output is None:
        output = default_manifest
    if output is not None and any(output == (destination / name).resolve() for name in RELEASE_FILES):
        raise ValueError("Choose a manifest output path separate from the release files")
    baseline = args.reference_manifest
    if baseline is not None and output is not None and baseline.resolve() == output:
        raise ValueError("Choose a separate output path for the new manifest")
    if baseline is None:
        baseline = next((path for path in (output, default_manifest)
                         if path is not None and path.is_file()), None)
    reference, publisher = load_reference(baseline) if baseline is not None else ({}, {})
    manifest = {
        "title": "Bluesky Social Dataset",
        "version": "v3",
        "doi": DOI,
        "publisher": RECORD,
        "publisher_metadata": API,
        "files": {},
        **publisher,
    }
    if args.check_publisher:
        manifest.update(check_publisher())

    failures = []
    if not args.verify_only:
        destination.mkdir(parents=True, exist_ok=True)
        curl = shutil.which("curl.exe") or shutil.which("curl")
        for name in RELEASE_FILES:
            path = destination / name
            if not path.exists():
                try:
                    if curl is None:
                        raise OSError("curl is required to download missing files")
                    download_file(path, curl, args.workers, reference)
                except (OSError, IntegrityError) as error:
                    failures.append(name)
                    print(f"FAILED {name}: {error}", flush=True)

    for name, (size, md5) in RELEASE_FILES.items():
        if name in failures:
            continue
        path = destination / name
        try:
            digest = verify_file(path, name, reference)
        except (OSError, IntegrityError) as error:
            failures.append(name)
            print(f"FAILED {name}: {error}", flush=True)
            if isinstance(error, IntegrityError) and not args.verify_only:
                quarantine([path])
            continue
        manifest["files"][name] = {
            "url": f"{RECORD}/files/{name}",
            "bytes": size,
            "publisher_md5": md5,
            "status": "verified",
            "sha256": digest,
            "verified_at_utc": utc_now(),
        }
        print(f"OK {name} ({size:,} bytes; MD5 and SHA-256 read from disk)", flush=True)

    if failures:
        action = "" if args.verify_only else " Run again to resume."
        raise IntegrityError(f"Unverified files: {', '.join(failures)}.{action}")
    if output is not None:
        save_manifest(output, manifest)
        print(f"Manifest: {output}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--verify-only", action="store_true", help="Read release files without modifying them")
    parser.add_argument("--check-publisher", action="store_true", help="Compare pins with Zenodo record metadata")
    parser.add_argument("--manifest", type=Path, help="Output manifest (download default: destination/manifest.json)")
    parser.add_argument("--reference-manifest", type=Path, help="Prior manifest used for digest comparison")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be positive")
    try:
        run(args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Verification failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
