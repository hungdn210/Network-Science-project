"""Stream the publisher's timelines into restartable Parquet chunks."""

from collections import Counter, deque
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from itertools import chain, islice
import json
import multiprocessing
from multiprocessing.connection import wait
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import tarfile
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter

import pyarrow as pa
import pyarrow.parquet as pq

from .config import PROJECT_ROOT, DataPaths, load_pass1
from .pass1_state import (
    RELEASE_MANIFEST, peak_rss_bytes, read_json, release_inputs, require_reuse_key,
    reuse_state, run_lock, run_provenance, utc_now, verified_inputs, write_json,
)
from .pass1_text import Superset, sampled, text_hash
from .records import canonical_row_json, classify

try:
    import orjson
except ImportError:
    orjson = None


MEMBERS_PER_CHUNK = 2000
ROWS_PER_GROUP = 65_536
GROUP_INPUT_BYTES = 32 * 1024**2
PARQUET_COMPRESSION = {"compression": "zstd", "compression_level": 3}
TEXT_EXCLUSIONS = ("null_or_missing", "empty", "whitespace_only")
POST_INTS = (
    "post_id", "user_id", "date", "reply_to", "replied_author", "thread_root",
    "thread_root_author", "quotes", "quoted_author", "repost_from", "reposted_author",
)
REQUIRED_FIELDS = frozenset(POST_INTS[:3])
SCHEMAS = {
    "posts": pa.schema(
        [(field, pa.int64()) for field in POST_INTS[:3]] + [("is_repost", pa.bool_())] +
        [(field, pa.int64()) for field in POST_INTS[3:]] +
        [(field, pa.bool_()) for field in ("lang_eng", "langs_null", "in_window")] +
        [(field, pa.int64()) for field in ("member_ordinal", "row_in_member")] +
        [("text_sha1", pa.binary(20)), ("langs", pa.list_(pa.string()))]
    ),
    "actions": pa.schema([
        ("actor", pa.int64()), ("target_author", pa.int64()), ("target_post_id", pa.int64()),
        ("layer", pa.string()), ("time", pa.int64()), ("time_kind", pa.string()),
        ("flags", pa.list_(pa.string())),
        ("source_post_id", pa.int64()), ("member_ordinal", pa.int64()), ("row_in_member", pa.int64()),
    ]),
    "authored_text": pa.schema([
        ("post_id", pa.int64()), ("user_id", pa.int64()), ("date", pa.int64()),
        ("lang_eng", pa.bool_()), ("in_window", pa.bool_()), ("text", pa.string()),
        ("member_ordinal", pa.int64()), ("row_in_member", pa.int64()),
    ]),
    "authored_text_candidates": pa.schema([
        ("post_id", pa.int64()), ("user_id", pa.int64()), ("date", pa.int64()),
        ("lang_eng", pa.bool_()), ("text", pa.string()), ("matched_terms", pa.list_(pa.string())),
    ]),
    "random_text_sample": pa.schema([
        ("post_id", pa.int64()), ("user_id", pa.int64()), ("date", pa.int64()),
        ("lang_eng", pa.bool_()), ("text", pa.string()),
    ]),
    "other_text": pa.schema([
        ("member_ordinal", pa.int64()), ("row_in_member", pa.int64()), ("text", pa.string()),
    ]),
    "row_fingerprints": pa.schema([
        ("post_id", pa.int64()), ("user_id", pa.int64()), ("row_sha256", pa.binary(32)),
    ]),
    "invalid_rows": pa.schema([
        ("member_ordinal", pa.int64()), ("row_in_member", pa.int64()), ("member_name", pa.string()),
        ("error_class", pa.string()), ("error_message", pa.string()), ("line_length", pa.int64()),
        ("line_sha256", pa.binary(32)), ("raw_bytes", pa.large_binary()),
    ]),
}
DICTIONARY_COLUMNS = {
    "user_id", "actor", "target_author", "thread_root_author", "replied_author", "quoted_author",
    "reposted_author", "layer", "time_kind", "date", "time", "member_ordinal", "langs",
}
NO_STATISTICS = {"text", "text_sha1", "row_sha256", "member_name", "error_message", "line_sha256", "raw_bytes"}


@dataclass(frozen=True)
class Settings:
    dictionary: Superset
    window_start: int
    window_end: int
    seed: int

    @classmethod
    def load(cls, project: Path):
        config = load_pass1(project)
        start = int(config.window_start.strftime("%Y%m%d")) * 10_000
        end = int(config.window_end.strftime("%Y%m%d")) * 10_000 + 2359
        return cls(Superset(config.superset_terms), start, end, config.sampling_seed)


def decode_row(line: bytes) -> dict:
    if orjson is not None:
        try:
            return orjson.loads(line)
        except orjson.JSONDecodeError:
            # Some releases can contain values accepted by the standard JSON
            # decoder but outside orjson's stricter input domain.
            pass
    return json.loads(line.decode("utf-8"))


class RowSchemaError(ValueError):
    """A decoded JSON row cannot be represented in the extraction schema."""


def checked_fields(row):
    if not isinstance(row, dict):
        raise RowSchemaError("Expected a JSON object")
    if not REQUIRED_FIELDS <= row.keys():
        field = min(REQUIRED_FIELDS - row.keys())
        raise RowSchemaError(f"{field}: required field is absent")
    for field in POST_INTS:
        value = row.get(field)
        if value is not None:
            if type(value) is not int:
                raise RowSchemaError(f"{field}: expected integer or null, got {type(value).__name__}")
            if not -(1 << 63) <= value < (1 << 63):
                raise RowSchemaError(f"{field}: integer is outside the signed 64-bit range")
    content = row.get("text")
    if content is not None and not isinstance(content, str):
        raise RowSchemaError(f"text: expected a string or null, got {type(content).__name__}")
    langs = row.get("langs")
    if isinstance(langs, str):
        langs = [langs]
    if langs is not None:
        if not isinstance(langs, list) or any(value is not None and not isinstance(value, str) for value in langs):
            raise RowSchemaError("langs: expected a string, list of strings or nulls, or null")
        # The standard JSON decoder can return unpaired escaped surrogates.
        for value in langs:
            if value is not None and not value.isascii():
                value.encode("utf-8")
    return content, langs


def row_fingerprint(row: dict) -> bytes:
    """Hash every released field, including fields omitted from the public schema."""
    return sha256(canonical_row_json(row)).digest()


def append_row(chunk: "Chunk", row: dict, settings: Settings, member: int, ordinal: int) -> None:
    content, langs = checked_fields(row)
    digest = text_hash(content)
    fingerprint = row_fingerprint(row)
    buffers = chunk.buffers
    actions = classify(row)
    is_repost = bool(actions and actions[0].layer == "repost")
    post_id, user_id, date = (row[key] for key in POST_INTS[:3])
    lang_eng = langs is not None and "eng" in langs
    in_window = date is not None and settings.window_start <= date <= settings.window_end
    buffers["posts"].append(
        (post_id, user_id, date, is_repost, *(row.get(key) for key in POST_INTS[3:]),
         lang_eng, langs is None, in_window, member, ordinal, digest, langs)
    )
    buffers["row_fingerprints"].append((post_id, user_id, fingerprint))
    for action in actions:
        buffers["actions"].append(
            (action.actor, action.target_author, action.target_post_id, action.layer, action.time,
             action.time_kind, sorted(action.flags), post_id, member, ordinal)
        )
    if is_repost:
        if content is not None:
            buffers["other_text"].append((member, ordinal, content))
        return
    if not content:
        chunk.excluded_authored_text["null_or_missing" if content is None else "empty"] += 1
        if content is not None:
            buffers["other_text"].append((member, ordinal, content))
        return
    if not content.strip():
        chunk.excluded_authored_text["whitespace_only"] += 1
        buffers["other_text"].append((member, ordinal, content))
        return
    buffers["authored_text"].append((post_id, user_id, date, lang_eng, in_window, content, member, ordinal))
    text_row = (post_id, user_id, date, lang_eng, content)
    hits = settings.dictionary.match(content)
    if hits:
        buffers["authored_text_candidates"].append((*text_row, hits))
    if lang_eng and in_window and post_id is not None and sampled(post_id, settings.seed):
        buffers["random_text_sample"].append(text_row)


def archive_members(archive: tarfile.TarFile):
    """Yield timeline members without retaining TarInfo objects for the entire tar."""
    while (member := archive.next()) is not None:
        archive.members.clear()
        if not member.isfile():
            continue
        name = PurePosixPath(member.name)
        if name.parent != PurePosixPath("user_posts") or name.suffix != ".jsonl":
            raise ValueError("Unexpected regular file in the posts archive")
        yield member


class Chunk:
    def __init__(self, directory: Path, index: int):
        self.filename = f"chunk-{index:06d}.parquet"
        self.paths = {name: directory / name / self.filename for name in SCHEMAS}
        self.buffers = {name: [] for name in SCHEMAS}
        self.counts = dict.fromkeys(SCHEMAS, 0)
        self.excluded_authored_text = dict.fromkeys(TEXT_EXCLUSIONS, 0)
        self.invalid_by_class = Counter()
        self.writers = {}

    def __enter__(self):
        return self

    def __exit__(self, *exception):
        try:
            if exception[0] is None:
                self.flush()
        finally:
            for writer in self.writers.values():
                writer.close()
        if exception[0] is None:
            for path in self.paths.values():
                path.with_suffix(".tmp").replace(path)

    def flush(self):
        for name, schema in SCHEMAS.items():
            if name not in self.writers:
                self.writers[name] = pq.ParquetWriter(
                    self.paths[name].with_suffix(".tmp"), schema, **PARQUET_COMPRESSION,
                    use_dictionary=[column for column in schema.names if column in DICTIONARY_COLUMNS],
                    write_statistics=[column for column in schema.names if column not in NO_STATISTICS],
                )
            rows = self.buffers[name]
            if rows:
                table = pa.Table.from_arrays(
                    [pa.array(values, type=field.type) for field, values in zip(schema, zip(*rows), strict=True)],
                    schema=schema,
                )
                self.writers[name].write_table(table, row_group_size=ROWS_PER_GROUP)
                self.counts[name] += len(rows)
                rows.clear()


def extract_chunk(archive, members, directory, index, start, settings):
    tick = perf_counter()
    end = start - 1
    buffered_bytes = 0
    buffered_rows = 0
    with Chunk(directory, index) as chunk:
        for end, member in enumerate(members, start=start):
            with archive.extractfile(member) as stream:
                for row_number, line in enumerate(stream, start=1):
                    try:
                        row = decode_row(line)
                    except (ValueError, RecursionError) as error:
                        quarantine(chunk, end, row_number, member.name, line, error)
                    else:
                        try:
                            append_row(chunk, row, settings, end, row_number)
                        except (RowSchemaError, UnicodeEncodeError, RecursionError) as error:
                            quarantine(chunk, end, row_number, member.name, line, error)
                    buffered_rows += 1
                    buffered_bytes += len(line)
                    if buffered_rows >= ROWS_PER_GROUP or buffered_bytes >= GROUP_INPUT_BYTES:
                        chunk.flush()
                        buffered_rows = buffered_bytes = 0
    return {
        "member_range": [start, end],
        "row_counts": chunk.counts,
        "invalid_by_class": dict(chunk.invalid_by_class),
        "excluded_authored_text": chunk.excluded_authored_text,
        "files": {table: {"name": file.name, "bytes": file.stat().st_size}
                  for table, file in chunk.paths.items()},
        "seconds": perf_counter() - tick,
        "peak_rss_bytes": peak_rss_bytes(),
    }


def quarantine(chunk, member, ordinal, name, line, error):
    error_class = type(error).__name__
    chunk.invalid_by_class[error_class] += 1
    chunk.buffers["invalid_rows"].append((member, ordinal, name, error_class, str(error), len(line),
                                         sha256(line).digest(), line))


def stage_members(archive, members, spool):
    # Stream whole members to disk. Queue size bounds the number of spooled
    # chunks, and an unusually large member does not have to fit in RAM.
    with tarfile.open(spool, mode="w", copybufsize=256 * 1024) as staged:
        for count, member in enumerate(members, start=1):
            copy = tarfile.TarInfo(member.name)
            copy.size = member.size
            with archive.extractfile(member) as stream:
                staged.addfile(copy, stream)
    return count


def init_worker(settings):
    global WORKER_SETTINGS
    WORKER_SETTINGS = settings
    parent = multiprocessing.parent_process()

    def stop_with_parent():
        wait([parent.sentinel])
        os._exit(1)

    Thread(target=stop_with_parent, daemon=True).start()


def extract_staged(spool, staging, index, start):
    with tarfile.open(spool, mode="r|", bufsize=256 * 1024) as archive:
        result = extract_chunk(archive, archive_members(archive), staging, index, start, WORKER_SETTINGS)
    spool.unlink()
    return result


def ordered_chunks(archive, directory, limit, chunk_size, settings, workers):
    for orphan in directory.glob("_workers-*"):
        if orphan.is_dir() and not orphan.is_symlink():
            # A worker from a killed driver may still be closing its handles.
            shutil.rmtree(orphan, ignore_errors=True)
    if workers == 1:
        yield from iter_chunks(archive, directory, limit, chunk_size, settings)
        return
    with TemporaryDirectory(prefix="_workers-", dir=directory) as scratch:
        staging = Path(scratch)
        for name in SCHEMAS:
            (staging / name).mkdir()
        with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"),
                                 initializer=init_worker, initargs=(settings,)) as pool:
            yield from iter_chunks(archive, directory, limit, chunk_size, settings, pool, workers, staging)


def iter_chunks(archive, directory, limit, chunk_size, settings, pool=None, workers=1, staging=None):
    remaining = islice(archive_members(archive), limit)
    pending = deque()
    members_seen = 0

    def publish():
        marker, future = pending.popleft()
        completed = future.result()
        for table, info in completed["files"].items():
            (staging / table / info["name"]).replace(directory / table / info["name"])
        write_json(marker, completed)
        return marker, completed, False

    for index, first in enumerate(remaining, start=1):
        members = chain((first,), islice(remaining, chunk_size - 1))
        marker = directory / "_chunks" / f"chunk-{index:06d}.json"
        start = members_seen + 1
        if marker.exists():
            while pending:
                yield publish()
            completed = read_completed(directory, marker)
            members_seen += sum(1 for _ in members)
            if [start, members_seen] != completed["member_range"]:
                raise ValueError(f"Archive membership differs from checkpoint {marker.name}")
            yield marker, completed, True
        elif pool is None:
            completed = extract_chunk(archive, members, directory, index, start, settings)
            members_seen = completed["member_range"][1]
            write_json(marker, completed)
            yield marker, completed, False
        else:
            spool = staging / f"chunk-{index:06d}.tar"
            members_seen += stage_members(archive, members, spool)
            pending.append((marker, pool.submit(extract_staged, spool, staging, index, start)))
            if len(pending) == workers:
                yield publish()
    while pending:
        yield publish()


def read_completed(directory: Path, marker: Path) -> dict:
    completed = read_json(marker)
    for name, info in completed["files"].items():
        file = directory / name / info["name"]
        if file.stat().st_size != info["bytes"]:
            raise ValueError(f"Completed file has the wrong size: {name}/{info['name']}")
    return completed


def pass1_directory(paths: DataPaths, limit_members: int | None, trial_suffix: str = "") -> Path:
    if trial_suffix and (limit_members is None or not trial_suffix.isascii() or not trial_suffix.isalpha()):
        raise ValueError("--trial-suffix requires --limit-members and must contain only ASCII letters")
    name = "pass1" if limit_members is None else f"pass1_trial_{limit_members}{trial_suffix}"
    return paths.derived / name


def pass1_reuse_state(project: Path, inputs: dict, limit_members: int | None,
                      members_per_chunk: int) -> dict:
    software = {
        "python": f"{platform.python_implementation()} {platform.python_version()}",
        "pyarrow": pa.__version__,
        "orjson": orjson.__version__ if orjson is not None else None,
        "zstd": PARQUET_COMPRESSION,
    }
    return reuse_state(project, inputs, software, limit_members=limit_members,
                       members_per_chunk=members_per_chunk)


def load_pass1_manifest(paths: DataPaths, limit_members: int | None = None, *,
                        project: Path = PROJECT_ROOT, members_per_chunk: int = MEMBERS_PER_CHUNK,
                        trial_suffix: str = "", check_raw: bool = True) -> tuple[Path, dict, dict]:
    """Validate finished pass-1 output for downstream readers."""
    directory = pass1_directory(paths, limit_members, trial_suffix)
    source = directory / "pass1_manifest.json"
    manifest = read_json(source)
    verified = paths.derived / RELEASE_MANIFEST
    inputs = release_inputs(paths.raw, verified) if check_raw else verified_inputs(verified)
    require_reuse_key(manifest, pass1_reuse_state(project, inputs, limit_members, members_per_chunk), source)
    return directory, manifest, inputs


def run_pass1(paths: DataPaths, limit_members: int | None = None, *, project: Path = PROJECT_ROOT,
              members_per_chunk: int = MEMBERS_PER_CHUNK, log_path: Path | None = None,
              trial_suffix: str = "", workers: int | None = None) -> dict:
    if (limit_members is not None and limit_members < 1) or members_per_chunk < 1:
        raise ValueError("Member limit and chunk size must be positive")
    directory = pass1_directory(paths, limit_members, trial_suffix)
    workers = load_pass1(project).workers if workers is None else workers
    if type(workers) is not int or not 1 <= workers <= 6:
        raise ValueError("--workers must be an integer from 1 to 6")
    log_path = log_path or directory / "pass1.log"
    tick = perf_counter()
    with run_lock(directory):
        inputs = release_inputs(paths.raw, paths.derived / RELEASE_MANIFEST)
        state = pass1_reuse_state(project, inputs, limit_members, members_per_chunk)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8", buffering=1) as logfile:
            def log(message):
                print(f"{utc_now()} {directory.name} {message}", file=logfile)

            return extract(paths, directory, state, project, inputs, log, tick, workers)


def extract(paths, directory, state, project, inputs, log, tick, workers):
    run = directory / "_run.json"
    manifest = directory / "pass1_manifest.json"
    chunk_dir = directory / "_chunks"
    saved = read_json(run) if run.exists() else None
    if saved is not None:
        require_reuse_key(saved, state, run)
    if manifest.exists():
        finished = read_json(manifest)
        require_reuse_key(finished, state, manifest)
        for marker in finished["member_ranges"]:
            read_completed(directory, chunk_dir / marker)
        log("already complete")
        return finished
    settings = Settings.load(project)
    provenance = run_provenance(project)
    started = saved["started_utc"] if saved is not None else utc_now()
    metadata = state | {
        "inputs": inputs, "input_manifest": RELEASE_MANIFEST,
        "provenance": provenance, "started_utc": started,
    }
    if saved is None:
        write_json(run, metadata)
    for name in SCHEMAS:
        (directory / name).mkdir(exist_ok=True)
    chunk_dir.mkdir(exist_ok=True)
    log(f"started or resumed workers={workers}")
    options = state["reuse_components"]["options"]
    limit = options["limit_members"]
    chunk_size = options["members_per_chunk"]
    totals = Counter(dict.fromkeys(SCHEMAS, 0))
    invalid = Counter()
    excluded_authored_text = Counter(dict.fromkeys(TEXT_EXCLUSIONS, 0))
    ranges = {}
    members = 0
    name = "user_posts.tar.gz"
    with (paths.raw / name).open("rb") as compressed:
        with tarfile.open(fileobj=compressed, mode="r|gz", bufsize=64 * 1024) as archive:
            for marker, completed, skipped in ordered_chunks(archive, directory, limit, chunk_size, settings, workers):
                members = completed["member_range"][1]
                ranges[marker.name] = completed
                totals.update(completed["row_counts"])
                invalid.update(completed["invalid_by_class"])
                excluded_authored_text.update(completed["excluded_authored_text"])
                rows = totals["posts"] + totals["invalid_rows"]
                status = "skipped" if skipped else "completed"
                log(f"{status} {marker.stem} through member={members:,} rows={rows:,} "
                    f"invalid_rows={totals['invalid_rows']:,}")
            compressed_bytes = compressed.tell()
    if not members:
        raise ValueError("Posts archive contains no timeline members")
    if release_inputs(paths.raw, paths.derived / RELEASE_MANIFEST) != inputs:
        raise ValueError("Release inputs changed while reading")
    peak = max(peak_rss_bytes(), *(item["peak_rss_bytes"] for item in ranges.values()))
    finished = metadata | options | {
        "scope": "full" if limit is None else "prefix",
        "ended_utc": utc_now(),
        "last_invocation_seconds": perf_counter() - tick,
        "completed_chunk_seconds": sum(item["seconds"] for item in ranges.values()),
        "peak_rss_bytes": peak,
        "members": members,
        "workers": workers,
        "input_rows": rows,
        "row_counts": dict(totals),
        "invalid_by_class": dict(invalid),
        "excluded_authored_text": dict(excluded_authored_text),
        "member_ranges": ranges,
        "compressed_bytes_read": compressed_bytes,
        "parquet_bytes": sum(file["bytes"] for item in ranges.values() for file in item["files"].values()),
    }
    write_json(manifest, finished)
    log(f"finished members={members:,} rows={rows:,} peak_rss_bytes={peak} parquet_bytes={finished['parquet_bytes']}")
    return finished
