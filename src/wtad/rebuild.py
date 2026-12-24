"""Compare rebuilt outputs against a saved results inventory."""

from hashlib import file_digest
from itertools import islice, zip_longest
import json
from math import isclose
import re

from .submission import check_public_text

RESULT_NAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*\.json")
SYNTHETIC_NAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*_synthetic\.[a-zA-Z0-9]+")
VOLATILE_RESULT_FIELDS = frozenset({
    "generation", "git", "seconds", "input_seconds", "elapsed_seconds", "warmup_seconds", "replay_seconds",
    "last_invocation_seconds", "completed_chunk_seconds", "extraction_chunk_seconds", "reconciliation_seconds",
    "seconds_by_phase", "runtime_seconds", "projected_real_runtime_seconds", "proposals_per_second",
    "peak_memory_bytes", "peak_rss_bytes", "peak_rss_upper_bound_bytes", "extraction_peak_rss_bytes",
    "reconciliation_peak_rss_bytes", "peak_process_rss_bytes", "sampled_peak_scratch_bytes",
    "sampled_peak_duckdb_spill_bytes",
})
ABSENT = object()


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


def _differences(baseline, rebuilt, path="$"):
    if isinstance(baseline, dict) and isinstance(rebuilt, dict):
        for key in sorted(baseline.keys() | rebuilt.keys()):
            child = f"{path}.{key}" if key.isidentifier() else f"{path}[{json.dumps(key)}]"
            yield from _differences(baseline.get(key, ABSENT), rebuilt.get(key, ABSENT), child)
    elif isinstance(baseline, list) and isinstance(rebuilt, list):
        for index, (before, after) in enumerate(zip_longest(baseline, rebuilt, fillvalue=ABSENT)):
            yield from _differences(before, after, f"{path}[{index}]")
    elif (type(baseline) in (int, float) and type(rebuilt) in (int, float)
          and (isinstance(baseline, float) or isinstance(rebuilt, float))):
        if not isclose(baseline, rebuilt, rel_tol=1e-9):
            yield path, baseline, rebuilt
    elif type(baseline) is not type(rebuilt) or baseline != rebuilt:
        yield path, baseline, rebuilt


def _display(value):
    if value is ABSENT:
        return "<missing>"
    return json.dumps(value, sort_keys=True)


def _results(directory):
    if not directory.is_dir():
        raise ValueError(f"Results directory does not exist: {directory}")
    return {path.name: path for path in directory.glob("*.json") if path.name != "MANIFEST.json" and path.is_file()}


def _read_result(path):
    contents = path.read_bytes()
    check_public_text(path.name, contents)
    return json.loads(contents, object_hook=lambda item: {
        key: value for key, value in item.items() if key not in VOLATILE_RESULT_FIELDS
    })


def compare_results(results_dir, baseline_dir):
    rebuilt = _results(results_dir)
    baseline = _results(baseline_dir)
    changed = False
    for name in sorted(baseline.keys() | rebuilt.keys()):
        if name not in rebuilt:
            print(f"MISSING {name}")
        elif name not in baseline:
            print(f"NEW {name}")
        else:
            differences = list(islice(_differences(_read_result(baseline[name]), _read_result(rebuilt[name])), 5))
            if not differences:
                print(f"SAME {name}")
                continue
            print(f"DIFFERENT {name}")
            for path, before, after in differences:
                print(f"  {path} baseline={_display(before)} rebuilt={_display(after)}")
        changed = True
    return int(changed)
