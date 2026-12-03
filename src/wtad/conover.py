"""Read and align the Conover et al. Twitter 2010 release."""

from collections import Counter
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import random
from typing import TextIO

DATA_DIRECTORY = Path("D:/Network_Science_Data/conover2011")
ARCHIVE_NAME = "icwsm_polarization.zip"
DOI = "10.5281/zenodo.4589065"
RECORD_API = "https://zenodo.org/api/records/4589065"
RELEASE_FILES = {
    ARCHIVE_NAME: (11_476_546, "0adf9e2dd0a60547556a00450cd9fa68"),
    "LICENSE.CC-BY-NC-ND-4.0.txt": (15_036, "9536ae5431be9e61b7e46c13d8074aa4"),
}
LAYERS = ("retweet", "mention")
PUBLISHED_SIDES = {"left": "A", "right": "B", "-": "-"}
EDGE_TYPES = {"retweet": "retweet", "reply": "mention"}


def release_directory(default=DATA_DIRECTORY):
    data_root = os.environ.get("WTAD_DATA_ROOT")
    return Path(data_root).expanduser() / "conover2011" if data_root else default


def verify_file(path, name, expected_size, expected_md5):
    """Check Zenodo's size and MD5 pins and compute a local SHA-256."""
    md5 = hashlib.md5(usedforsecurity=False)
    sha256 = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while block := stream.read(1024**2):
            size += len(block)
            md5.update(block)
            sha256.update(block)
    if (size, md5.hexdigest()) != (expected_size, expected_md5):
        raise ValueError(f"{name}: got {size:,} bytes and MD5 {md5.hexdigest()}, expected "
                         f"{expected_size:,} bytes and MD5 {expected_md5}")
    return {"bytes": size, "md5": expected_md5, "sha256": sha256.hexdigest()}


@dataclass(frozen=True, slots=True)
class Event:
    actor: int
    target: int
    layer: str
    timestamp: int
    attributes: str


def read_nodes(stream: TextIO) -> dict[int, str]:
    labels = {}
    for line in stream:
        node, side = line.rstrip("\r\n").split("\t")
        node = int(node)
        if node in labels or side not in PUBLISHED_SIDES:
            raise ValueError("Unexpected label or repeated node in Conover .nodes file")
        labels[node] = PUBLISHED_SIDES[side]
    return labels


def read_edges(stream: TextIO) -> list[Event]:
    result = []
    for line in stream:
        source, target, attributes = line.rstrip("\r\n").split("\t", 2)
        kind, _, timestamp, *_ = attributes.split("\t", 3)
        if kind not in EDGE_TYPES:
            raise ValueError(f"Unexpected Conover edge type {kind!r}")
        actor, recipient = (target, source) if kind == "retweet" else (source, target)
        result.append(Event(int(actor), int(recipient), EDGE_TYPES[kind], int(timestamp), attributes))
    return result


def largest_component(events, *, weighted=False):
    import networkx as nx

    graph = nx.Graph()
    if weighted:
        counts = Counter(tuple(sorted((row.actor, row.target))) for row in events if row.actor != row.target)
        graph.add_weighted_edges_from((a, b, count) for (a, b), count in sorted(counts.items()))
    else:
        graph.add_edges_from((row.actor, row.target) for row in events)
    if not graph:
        return graph
    return graph.subgraph(max(nx.connected_components(graph), key=len)).copy()


def published_components(combined, labels, published):
    """Recover the two released largest components in the shared user index."""
    def signatures(rows, sides):
        return Counter((sides[row.actor], sides[row.target], row.actor == row.target, row.attributes)
                       for row in rows)

    result = {}
    for layer in LAYERS:
        local_rows, local_labels = published[layer]
        rows = [row for row in combined if row.layer == layer]
        nodes = set(largest_component(rows))
        result[layer] = [row for row in rows if row.actor in nodes and row.target in nodes]
        if (Counter(labels[node] for node in nodes) != Counter(local_labels.values())
                or signatures(result[layer], labels) != signatures(local_rows, local_labels)):
            raise ValueError(f"Shared index does not reproduce the released {layer} component")
    return result


def holdout_labels(graph):
    """Reproduce the pilot's weighted modularity split and label propagation."""
    import numpy as np
    from scipy.sparse import csr_matrix
    from scipy.sparse.linalg import LinearOperator, eigsh

    nodes = sorted(graph)
    if len(nodes) < 2:
        raise ValueError("The early retweet component needs at least two accounts")
    index = {node: i for i, node in enumerate(nodes)}
    rows, columns, values = [], [], []
    for a, b, weight in graph.edges(data="weight"):
        rows.extend((index[a], index[b]))
        columns.extend((index[b], index[a]))
        values.extend((weight, weight))
    adjacency = csr_matrix((values, (rows, columns)), shape=(len(nodes), len(nodes)), dtype=float)
    degree = np.asarray(adjacency.sum(axis=1)).ravel()
    modularity = LinearOperator(adjacency.shape,
                                matvec=lambda x: adjacency @ x - degree * (degree @ x) / degree.sum(),
                                dtype=float)
    start = np.random.default_rng(0).standard_normal(len(nodes))
    _, vectors = eigsh(modularity, k=1, which="LA", v0=start)
    vector = vectors[:, 0]
    if vector[np.argmax(np.abs(vector))] < 0:
        vector = -vector
    groups = {node: int(vector[index[node]] < 0) for node in nodes}

    rng = random.Random(0)
    for _ in range(200):
        rng.shuffle(nodes)
        changed = 0
        for node in nodes:
            scores = [0, 0]
            for neighbor, weight in graph[node].items():
                scores[groups[neighbor]] += weight["weight"]
            if scores[0] != scores[1]:
                group = int(scores[1] > scores[0])
                changed += groups[node] != group
                groups[node] = group
        if not changed:
            break
    return groups
