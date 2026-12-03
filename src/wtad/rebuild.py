"""Compare rebuilt outputs against a saved results inventory."""

from hashlib import file_digest
import json
import re

RESULT_NAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*\.json")
SYNTHETIC_NAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*_synthetic\.[a-zA-Z0-9]+")


def rebuild_check(manifest, results_dir, only=(), *, synthetic=False):
    if any(not RESULT_NAME.fullmatch(name) or name == "MANIFEST.json" for name in only):
        raise ValueError("--only requires a result filename such as rq1.json.")
    baseline = json.loads(manifest.read_bytes())
    if not isinstance(baseline, dict) or baseline.get("schema_version") != 1:
        raise ValueError("Unsupported results manifest schema.")
    if not isinstance(baseline.get("artifacts"), dict):
        raise ValueError("Missing artifacts object in the results manifest.")
    if not results_dir.is_dir():
        raise ValueError("The rebuilt results directory does not exist.")
    directories = {"results": results_dir}
    if synthetic:
        directories["figures"] = results_dir.parent / "figures"
    expected = {}
    for name, entry in baseline["artifacts"].items():
        directory, _, filename = name.partition("/")
        if directory not in directories or (synthetic and not SYNTHETIC_NAME.fullmatch(filename)):
            continue
        if directory == "results" and (not RESULT_NAME.fullmatch(filename) or filename == "MANIFEST.json"):
            raise ValueError("Invalid result entry in the results manifest.")
        digest = entry.get("sha256") if isinstance(entry, dict) else None
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"Invalid SHA-256 in the results manifest for {name}.")
        expected[name] = digest
    if not any(name.startswith("results/") for name in expected):
        raise ValueError("The manifest contains no matching result JSON entries.")
    actual = {
        f"{directory}/{path.name}": path
        for directory, root in directories.items()
        for path in root.glob("*.json" if directory == "results" else "*")
        if path.name != "MANIFEST.json" and (not synthetic or SYNTHETIC_NAME.fullmatch(path.name))
    }
    requested = {f"results/{name}" for name in only}
    if only:
        expected = {name: digest for name, digest in expected.items() if name in requested}
        actual = {name: path for name, path in actual.items() if name in requested}
    discrepancies = 0
    for name in sorted((requested if only else actual.keys()) - expected.keys()):
        print(f"UNMANIFESTED {name}")
        discrepancies += 1
    for name, digest in sorted(expected.items()):
        path = actual.get(name)
        if path is None or not path.is_file():
            print(f"MISSING {name}")
            discrepancies += 1
            continue
        with path.open("rb") as stream:
            actual_digest = file_digest(stream, "sha256").hexdigest()
        if actual_digest != digest:
            print(f"CHANGED {name} expected={digest} actual={actual_digest}")
            discrepancies += 1
        else:
            print(f"MATCH {name}")
    results = sum(name.startswith("results/") for name in expected)
    figure_count = f", {len(expected) - results} expected figures" if synthetic else ""
    print(f"rebuild-check: {results} expected results{figure_count}, {discrepancies} discrepancies")
    return int(bool(discrepancies))
