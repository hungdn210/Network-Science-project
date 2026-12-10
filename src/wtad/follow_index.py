"""Build a memory-mappable adjacency index for the Failla v3 follow snapshot."""

from hashlib import file_digest
from math import ceil
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

import duckdb
import numpy as np
import pyarrow as pa

from .pass1_state import read_json, run_lock, write_json

VERSION = 1
FOLLOW_FILE = "followers.csv.gz"
FOLLOW_DIRECTORY = "follow"
INDEX_DIRECTORY = "index"
INDEX_MANIFEST = "manifest.json"


def private_directory(paths, project):
    path = (paths.derived / FOLLOW_DIRECTORY).resolve()
    if path.is_relative_to(project.resolve()):
        raise ValueError("Follow index and pair scores require private storage outside the repository.")
    return path


def build_index(paths, project):
    source = paths.raw / FOLLOW_FILE
    parent = private_directory(paths, project)
    destination = parent / INDEX_DIRECTORY
    with run_lock(parent):
        before = source.stat()
        identity = {"bytes": before.st_size, "mtime_ns": before.st_mtime_ns}
        if destination.exists():
            receipt = read_json(destination / INDEX_MANIFEST)
            if receipt["version"] == VERSION and all(receipt["input"][k] == v for k, v in identity.items()):
                return receipt
            raise ValueError("Follow index inputs changed. Use a fresh private follow output directory.")

        with TemporaryDirectory(dir=parent) as scratch:
            stage = Path(scratch) / "index"
            stage.mkdir()
            with duckdb.connect(config={"threads": 4, "memory_limit": "3GB", "temp_directory": scratch}) as db:
                receipt = _build(db, source, stage)
            with source.open("rb") as stream:
                identity["sha256"] = file_digest(stream, "sha256").hexdigest()
            after = source.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise ValueError("Follow input changed while building the index.")
            receipt.update(version=VERSION, input=identity)
            write_json(stage / INDEX_MANIFEST, receipt)
            stage.rename(destination)
    return receipt


def _build(db, source, stage):
    # The authors' join_follower_graph.py writes follower first, including when
    # reading incoming lists. encode_users.py and clean_data.py share enc_users.txt.
    db.execute("SET preserve_insertion_order = false")
    db.execute("""CREATE TEMP TABLE edges AS
        SELECT DISTINCT follower, followee
        FROM read_csv(?, header=false, compression='gzip', delim=',',
                      columns={'follower':'UINTEGER', 'followee':'UINTEGER'})
        WHERE follower IS DISTINCT FROM followee OR follower IS NULL""", [str(source)])
    if db.execute("SELECT 1 FROM edges WHERE follower IS NULL OR followee IS NULL LIMIT 1").fetchone():
        raise ValueError("Follow snapshot contains a missing endpoint.")
    inbound = db.sql("""SELECT followee, count(*) AS degree FROM edges
                       GROUP BY followee ORDER BY followee""").fetchnumpy()
    ids, degrees = inbound["followee"], inbound["degree"]
    edge_count = int(degrees.sum())
    if disk_usage(stage).free < 4 * edge_count:
        raise OSError("Insufficient free disk space for the followee array.")
    # Break equal-degree ties by encoded ID to remove exactly ceil(1%).
    top = np.zeros(len(ids), dtype=bool)
    cutoff = ceil(len(ids) / 100)
    top[np.lexsort((ids, -degrees))[:cutoff]] = True
    db.register("top", pa.table({"followee": ids[top]}))
    outbound = db.sql("""SELECT follower, count(*) AS degree,
                         count(*) FILTER (WHERE t.followee IS NULL) AS trimmed_degree
                         FROM edges LEFT JOIN top t USING (followee)
                         GROUP BY follower ORDER BY follower""").fetchnumpy()
    arrays = {
        "users": outbound["follower"],
        "offsets": np.r_[0, outbound["degree"].cumsum()],
        "trimmed_degrees": outbound["trimmed_degree"],
        "targets": ids,
        "in_degrees": degrees,
        "top": top,
    }
    for name, values in arrays.items():
        np.save(stage / f"{name}.npy", values, allow_pickle=False)
    filename = stage / "followees.npy"
    if edge_count:
        following = np.lib.format.open_memmap(filename, mode="w+", dtype=np.uint32, shape=(edge_count,))
        start = 0
        reader = db.sql("SELECT followee FROM edges ORDER BY follower, followee").to_arrow_reader(1_000_000)
        for batch in reader:
            stop = start + batch.num_rows
            following[start:stop] = batch.column(0).to_numpy()
            start = stop
        following.flush()
        del following
    else:
        np.save(filename, np.empty(0, dtype=np.uint32), allow_pickle=False)

    def null_totals(d):
        return {"edges": int(d.sum()), "in_degree_factorial_sum": int(d @ (d - 1))}

    return {"follower_accounts": len(arrays["users"]), "followee_accounts": len(ids),
            "top_accounts_removed": cutoff, "full": null_totals(degrees), "trimmed": null_totals(degrees[~top])}


class FollowIndex:
    def __init__(self, directory):
        self.receipt = read_json(directory / INDEX_MANIFEST)
        if self.receipt["version"] != VERSION:
            raise ValueError("Unsupported follow index version. Rebuild the follow index.")
        for name in ("users", "offsets", "trimmed_degrees", "targets", "in_degrees", "top", "followees"):
            setattr(self, name, np.load(directory / f"{name}.npy", mmap_mode="r", allow_pickle=False))

    def outgoing(self, position):
        return self.followees[self.offsets[position]:self.offsets[position + 1]]
