"""Reuse keys, provenance, and crash-safe publication for pass 1."""

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile

from .config import PASS1_CONFIG_FILE, SUPERSET_TERMS_FILE


RELEASE_MANIFEST = "manifests/failla_v3_t2_verified.json"
INPUT_FILES = ("user_posts.tar.gz", "interactions.csv.gz")
CONFIG_FILES = (PASS1_CONFIG_FILE, SUPERSET_TERMS_FILE)
PASS1_MODULES = (
    "src/wtad/__init__.py",
    "src/wtad/config.py",
    "src/wtad/pass1.py",
    "src/wtad/pass1_state.py",
    "src/wtad/pass1_text.py",
    "src/wtad/records.py",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def write_json(path: Path, data: dict) -> None:
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix=f".{path.stem}-", suffix=".tmp", delete_on_close=False,
    ) as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
        stream.close()
        Path(stream.name).replace(path)


def verified_inputs(manifest: Path) -> dict:
    entries = read_json(manifest)["files"]
    inputs = {}
    for name in INPUT_FILES:
        entry = entries[name]
        if not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise ValueError(f"Input does not match the verified manifest entry for {name}")
        inputs[name] = {"bytes": entry["bytes"], "sha256": entry["sha256"]}
    return inputs


def release_inputs(raw: Path, manifest: Path) -> dict:
    inputs = verified_inputs(manifest)
    for name, entry in inputs.items():
        info = (raw / name).stat()
        if info.st_size != entry["bytes"]:
            raise ValueError(f"Input does not match the verified manifest entry for {name}")
        entry["mtime_ns"] = info.st_mtime_ns
    return inputs


def file_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def reuse_state(project: Path, inputs: dict, software: dict, *,
                limit_members: int | None, members_per_chunk: int) -> dict:
    components = {
        "modules": {name: file_sha256(project / name) for name in PASS1_MODULES},
        "config": {name: file_sha256(project / name) for name in CONFIG_FILES},
        "software": software,
        "inputs": {name: {"bytes": entry["bytes"], "sha256": entry["sha256"]}
                   for name, entry in inputs.items()},
        "options": {"limit_members": limit_members, "members_per_chunk": members_per_chunk},
    }
    encoded = json.dumps(components, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"reuse_key": sha256(encoded).hexdigest(), "reuse_components": components}


def require_reuse_key(saved: dict, current: dict, source: Path) -> None:
    saved_key = saved.get("reuse_key")
    if saved_key is None:
        raise ValueError(f"{source}: missing pass-1 reuse key (checkpoint predates T3c)")
    if saved_key == current["reuse_key"]:
        return

    previous = saved.get("reuse_components", {})
    expected = current["reuse_components"]
    differences = []
    for section in sorted(previous.keys() | expected.keys()):
        old = previous.get(section, {})
        new = expected.get(section, {})
        differences.extend(
            f"{section}.{name}" for name in sorted(old.keys() | new.keys())
            if name not in old or name not in new or old[name] != new[name]
        )
    detail = ", ".join(differences) or "stored digest"
    raise ValueError(f"{source}: pass-1 reuse key differs: {detail}")


def git_state(project: Path) -> dict:
    def git(*arguments, check=True):
        return subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.excludesFile=", *arguments],
            cwd=project, capture_output=True, check=check,
        )

    branch = git("symbolic-ref", "--short", "HEAD", check=False).stdout.decode().strip() or None
    head = git("rev-parse", "--verify", "HEAD", check=False).stdout.decode().strip() or None
    diff_options = ("--binary", "--no-ext-diff", "--no-textconv", "--no-color")
    diff = git("diff", "--cached", *diff_options, "--").stdout
    diff += git("diff", *diff_options, "--").stdout

    untracked = git("ls-files", "--others", "--exclude-standard", "-z").stdout
    digest = sha256(diff)
    for name in sorted(filter(None, untracked.split(b"\0"))):
        digest.update(name + b"\0" + sha256((project / os.fsdecode(name)).read_bytes()).digest())
    return {"head": head, "branch": branch, "dirty": bool(diff or untracked),
            "diff_sha256": digest.hexdigest()}


def run_provenance(project: Path) -> dict:
    return {"git": git_state(project), "uv_lock_sha256": file_sha256(project / "uv.lock")}


@contextmanager
def run_lock(directory: Path):
    """Release the writer lock even if the operating system kills the process."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a+b") as file:
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("This output directory already has an active writer") from error
        yield


def peak_rss_bytes() -> int:
    if sys.platform != "win32":
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak if sys.platform == "darwin" else peak * 1024

    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("page_fault_count", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                "peak_working_set", "working_set", "quota_peak_paged_pool",
                "quota_paged_pool", "quota_peak_nonpaged_pool", "quota_nonpaged_pool",
                "pagefile_usage", "peak_pagefile_usage",
            )
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD,
    ]
    kernel.K32GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return counters.peak_working_set
