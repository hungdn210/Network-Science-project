"""Download or verify Conover et al. (2011), Zenodo record 4589065."""

import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from wtad.conover import DATA_DIRECTORY, DOI, RECORD_API, RELEASE_FILES, release_directory, verify_file


def check_publisher():
    with urlopen(RECORD_API, timeout=45) as response:
        record = json.load(response)
    files = record["files"]
    published = {item["key"]: (item["size"], item["checksum"]) for item in files}
    expected = {name: (size, f"md5:{md5}") for name, (size, md5) in RELEASE_FILES.items()}
    if record["doi"] != DOI or len(files) != len(expected) or published != expected:
        raise ValueError("Zenodo DOI, file list, sizes or checksums differ from the pinned release")
    print(f"Publisher OK: {DOI}, {len(expected)} pinned file entries", flush=True)


def download_file(path):
    url = f"{RECORD_API}/files/{path.name}/content"
    size, _ = RELEASE_FILES[path.name]
    with NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            with urlopen(url, timeout=60) as response:
                remaining = size
                while block := response.read(min(1024**2, remaining + 1)):
                    remaining -= len(block)
                    if remaining < 0:
                        raise ValueError(f"{path.name}: download exceeds pinned size")
                    stream.write(block)
            stream.close()
            summary = verify_file(temporary, path.name, *RELEASE_FILES[path.name])
            temporary.replace(path)
            return summary
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true", help="Verify local files offline")
    args = parser.parse_args(argv)
    try:
        if not args.verify_only:
            check_publisher()
        for name in RELEASE_FILES:
            path = release_directory(DATA_DIRECTORY) / name
            if path.is_symlink():
                raise ValueError(f"{path}: unexpected symlink")
            if args.verify_only or path.exists():
                summary = verify_file(path, name, *RELEASE_FILES[name])
            else:
                summary = download_file(path)
            print(f"Verified {name}: {summary['bytes']:,} bytes, MD5 {summary['md5']}, "
                  f"SHA-256 {summary['sha256']}", flush=True)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Conover: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
