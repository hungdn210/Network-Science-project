# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "matplotlib"]
# ///
"""Task 2: describe the reply, repost and quote networks and compare with chance.

Run:  uv run network_description.py [--data FOLDER] [--out FOLDER]

By default the two private CSV files are read from the folder above this script
and the results are written next to the script. Only aggregates are written.

Definitions (course lectures)
  Degrees       in = number of distinct accounts that reacted to you,
                out = number of distinct accounts you reacted to. Count ignored.
  Log bins      each bin is twice as wide as the one before: 1, 2-3, 4-7, 8-15, ...
                P(k) = accounts in bin / (bin width * all accounts) (Lecture 1).
  Reciprocity   links whose reverse link also exists / all links (Lecture 2).
  Clustering    mean of C_i over all accounts; C_i = 0 if an account has fewer
                than two neighbours (Lecture 2). Direction ignored.
  Assortativity Pearson correlation of the degrees at the two ends of a link,
                and knn(k) = mean of knn_i over accounts with degree k
                (Lecture 2). Direction ignored.
  Chance        20 networks per layer from swaps A->B, C->D  =>  A->D, C->B.
                A swap that makes a self-link or an existing link is skipped.
                Every network starts from the real one and gets 10 completed
                swaps per link, so all in- and out-degrees stay the same.
An account belongs to a layer if it has at least one link in that layer.
"""
import argparse
import csv
import random
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import sparse

SEED = 20261210
N_RANDOM = 20
SWAPS_PER_LINK = 10
LAYERS = ["reply", "repost", "quote"]
TOPICS = {
    "israel_palestine": "Israel–Palestine",
    "russia_ukraine": "Russia–Ukraine",
}
EXPECTED_LINKS = {  # from the task sheet, 10 December 2026
    "israel_palestine": {"reply": 37307, "repost": 116146, "quote": 18596},
    "russia_ukraine": {"reply": 7483, "repost": 19564, "quote": 4089},
}
BLUE, ORANGE, INK, GREY = "#2a78d6", "#eb6834", "#0b0b0b", "#898781"


# ---------------------------------------------------------------- data

def read_topic(path):
    """Return {layer: (source, target, number of accounts, reactions)}."""
    rows = {layer: [] for layer in LAYERS}
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            rows[row["layer"]].append((row["source"], row["target"], int(row["count"])))
    layers = {}
    for layer, links in rows.items():
        if len({(s, t) for s, t, _ in links}) != len(links):
            raise ValueError(f"{path.name}, {layer}: the same link appears twice")
        if any(s == t for s, t, _ in links):
            raise ValueError(f"{path.name}, {layer}: self-link found")
        accounts = sorted({a for s, t, _ in links for a in (s, t)})
        number = {a: i for i, a in enumerate(accounts)}
        layers[layer] = (
            [number[s] for s, _, _ in links],
            [number[t] for _, t, _ in links],
            len(accounts),
            sum(c for _, _, c in links),
        )
    return layers


# ---------------------------------------------------------------- measures

def measure(source, target, n):
    """Reciprocity, clustering, assortativity r, undirected degree and knn_i."""
    ones = np.ones(len(source), dtype=np.int64)
    directed = sparse.csr_array((ones, (source, target)), shape=(n, n))
    reciprocity = directed.multiply(directed.T).sum() / len(source)

    undirected = ((directed + directed.T) > 0).astype(np.int64).tocsr()
    k = np.asarray(undirected.sum(axis=1)).ravel()

    # (A^2 * A) summed over a row counts every triangle at i twice
    twice_triangles = np.asarray((undirected @ undirected).multiply(undirected).sum(axis=1)).ravel()
    possible = k * (k - 1)
    c = np.divide(twice_triangles, possible, out=np.zeros(n), where=possible > 0)

    ends = undirected.tocoo()  # holds each link in both directions
    r = np.corrcoef(k[ends.row], k[ends.col])[0, 1]
    knn_i = (undirected @ k) / k
    return {"reciprocity": reciprocity, "clustering": c.mean(), "assortativity_r": r,
            "undirected_links": int(k.sum() // 2)}, k, knn_i


def randomise(source, target, rng):
    """Degree-preserving link swaps. Returns the new targets (sources keep theirs)."""
    target = list(target)
    m = len(source)
    links = set(zip(source, target))
    goal, done, tries = SWAPS_PER_LINK * m, 0, 0
    while done < goal:
        tries += 1
        if tries > 100 * goal:
            raise RuntimeError("too many skipped swaps")
        i, j = int(rng.random() * m), int(rng.random() * m)
        a, b, c, d = source[i], target[i], source[j], target[j]
        if a == d or c == b or (a, d) in links or (c, b) in links:
            continue
        links.remove((a, b))
        links.remove((c, d))
        links.add((a, d))
        links.add((c, b))
        target[i], target[j] = d, b
        done += 1
    return target


# ---------------------------------------------------------------- log bins

def bin_edges(largest):
    return 2 ** np.arange(int(np.log2(largest)) + 2)


def bin_centres(edges):
    return np.sqrt(edges[:-1] * (edges[1:] - 1))  # geometric middle of the whole numbers


def degree_distribution(degrees):
    edges = bin_edges(degrees.max())
    counts = np.histogram(degrees[degrees > 0], bins=edges)[0]
    p = counts / (np.diff(edges) * len(degrees))
    return bin_centres(edges)[counts > 0], p[counts > 0]


def knn_by_bin(k, knn_i, edges):
    """Mean knn_i of the accounts in each degree bin (NaN if the bin is empty)."""
    which = np.digitize(k, edges) - 1
    size = np.bincount(which, minlength=len(edges) - 1)[: len(edges) - 1]
    total = np.bincount(which, weights=knn_i, minlength=len(edges) - 1)[: len(edges) - 1]
    return np.divide(total, size, out=np.full(len(size), np.nan), where=size > 0)


# ---------------------------------------------------------------- figures

def style():
    plt.rcParams.update({
        "font.family": "sans-serif", "font.size": 8.5, "axes.titlesize": 9.5,
        "axes.edgecolor": "#c3c2b7", "axes.linewidth": 0.8, "axes.labelcolor": "#52514e",
        "xtick.color": "#898781", "ytick.color": "#898781", "text.color": INK,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": "#e1e0d9", "grid.linewidth": 0.6,
        "axes.axisbelow": True, "legend.frameon": False, "pdf.fonttype": 42,
        "xtick.minor.size": 0, "ytick.minor.size": 0,
    })


def save(fig, path):
    fig.savefig(path, metadata={"CreationDate": None})  # same bytes on every run
    plt.close(fig)


def grid(title, xlabel, ylabel):
    fig, axes = plt.subplots(2, 3, figsize=(7.2, 5.2), sharex=True, sharey=True,
                             layout="constrained")
    fig.suptitle(title, fontsize=11, x=0.01, ha="left")
    for row, topic in enumerate(TOPICS):
        for col, layer in enumerate(LAYERS):
            ax = axes[row, col]
            ax.set(xscale="log", yscale="log")
            ax.set_title(f"{TOPICS[topic]}, {layer}", loc="left")
            if row == 1:
                ax.set_xlabel(xlabel)
            if col == 0:
                ax.set_ylabel(ylabel)
    return fig, axes


def plot_degrees(results, path):
    fig, axes = grid("Degree distributions of the reaction networks",
                     "degree k (accounts)", "share of accounts P(k)")
    for row, topic in enumerate(TOPICS):
        for col, layer in enumerate(LAYERS):
            res, ax = results[topic, layer], axes[row, col]
            for degrees, colour, marker, label in (
                (res["k_in"], BLUE, "o", "in-degree (accounts that reacted to them)"),
                (res["k_out"], ORANGE, "s", "out-degree (accounts they reacted to)"),
            ):
                ax.plot(*degree_distribution(degrees), color=colour, marker=marker, lw=1.6, ms=5,
                        mec="white", mew=0.6, label=label)
            ax.text(0.04, 0.05, f"degree 0, not shown:\nin {np.mean(res['k_in'] == 0):.0%}, "
                    f"out {np.mean(res['k_out'] == 0):.0%}", transform=ax.transAxes,
                    fontsize=7.5, color="#52514e")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="outside lower center", ncols=2)
    save(fig, path)


def plot_knn(results, path):
    fig, axes = grid("Average degree of neighbours by degree, direction ignored",
                     "degree k", "mean neighbour degree knn(k)")
    for row, topic in enumerate(TOPICS):
        for col, layer in enumerate(LAYERS):
            res, ax = results[topic, layer], axes[row, col]
            x, real, rand = res["knn_x"], res["knn_real"], res["knn_random"]
            ok = ~np.isnan(rand).any(axis=0)
            ax.fill_between(x[ok], rand[:, ok].min(0), rand[:, ok].max(0), color=GREY,
                            alpha=0.3, lw=0)
            ax.plot(x[ok], rand[:, ok].mean(0), color=GREY, lw=1.6, ls="--", marker="s", ms=4,
                    mec="white", mew=0.6,
                    label=f"random networks, same degrees (mean and range of {N_RANDOM})")
            ok = ~np.isnan(real)
            ax.plot(x[ok], real[ok], color=BLUE, lw=1.6, marker="o", ms=5, mec="white", mew=0.6,
                    label="real network")
            ax.text(0.04, 0.05, f"real r = {res['real']['assortativity_r']:.2f}".replace("-", "−"),
                    transform=ax.transAxes, fontsize=7.5, color="#52514e")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="outside lower center", ncols=2)
    save(fig, path)


def plot_comparison(results, path):
    measures = [("reciprocity", "Reciprocity"), ("clustering", "Clustering coefficient"),
                ("assortativity_r", "Degree assortativity r")]
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 3.1), sharey=True, layout="constrained")
    fig.suptitle("Real networks and random networks with the same degrees", fontsize=11,
                 x=0.01, ha="left")
    rows = [(t, l) for t in TOPICS for l in LAYERS]
    y = np.array([0, 1, 2, 3.6, 4.6, 5.6])
    for ax, (key, title) in zip(axes, measures):
        real = [results[r]["real"][key] for r in rows]
        rand = np.array([[m[key] for m in results[r]["random"]] for r in rows])
        ax.hlines(y, real, rand.mean(1), color="#c3c2b7", lw=1.2, zorder=1)
        ax.hlines(y, rand.min(1), rand.max(1), color=GREY, lw=7, alpha=0.5, zorder=2)
        ax.scatter(rand.mean(1), y, color=INK, marker="|", s=110, lw=1.2, zorder=5,
                   label=f"random networks (line: mean of {N_RANDOM}, grey bar: range)")
        ax.scatter(real, y, color=BLUE, s=38, ec="white", lw=0.6, zorder=4, label="real network")
        ax.set_title(title, loc="left")
        ax.grid(axis="y", visible=False)
        if key == "assortativity_r":
            ax.axvline(0, color="#c3c2b7", lw=1)
        else:
            ax.set_xlim(left=-0.03 * max(real))  # keeps marks at zero whole
    axes[0].set_yticks(y, [f"{TOPICS[t]}, {l}" for t, l in rows], color=INK)
    axes[0].invert_yaxis()
    fig.legend(*axes[0].get_legend_handles_labels(), loc="outside lower center", ncols=2)
    save(fig, path)


# ---------------------------------------------------------------- main

def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Task 2: network description")
    parser.add_argument("--data", type=Path, default=here.parent, help="folder with the two CSV files")
    parser.add_argument("--out", type=Path, default=here, help="folder for the table and figures")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    results, table = {}, []
    for topic in TOPICS:
        data = read_topic(args.data / f"reactions_{topic}.csv")
        for layer in LAYERS:
            source, target, n, reactions = data[layer]
            if len(source) != EXPECTED_LINKS[topic][layer]:
                raise ValueError(f"{topic}, {layer}: {len(source)} links, "
                                 f"expected {EXPECTED_LINKS[topic][layer]}")
            real, k, knn_i = measure(source, target, n)
            k_in, k_out = np.bincount(target, minlength=n), np.bincount(source, minlength=n)

            draws = []
            for run in range(N_RANDOM):
                rng = random.Random(f"{SEED}-{topic}-{layer}-{run}")
                shuffled = randomise(source, target, rng)
                assert np.array_equal(np.bincount(shuffled, minlength=n), k_in)
                draws.append(measure(source, shuffled, n))

            edges = bin_edges(max(d[1].max() for d in draws + [(real, k, knn_i)]))
            results[topic, layer] = {
                "real": real, "random": [d[0] for d in draws], "k_in": k_in, "k_out": k_out,
                "knn_x": bin_centres(edges), "knn_real": knn_by_bin(k, knn_i, edges),
                "knn_random": np.array([knn_by_bin(d[1], d[2], edges) for d in draws]),
            }
            row = {
                "topic": topic, "layer": layer, "accounts": n, "links": len(source),
                "reactions": reactions, "undirected_links": real["undirected_links"],
                "mean_degree": len(source) / n,  # the same for in and out
                "max_in_degree": k_in.max(), "max_out_degree": k_out.max(),
                "share_in_degree_0": np.mean(k_in == 0), "share_out_degree_0": np.mean(k_out == 0),
            }
            for key in ("reciprocity", "clustering", "assortativity_r"):
                values = [d[0][key] for d in draws]
                row |= {key: real[key], f"{key}_random_mean": np.mean(values),
                        f"{key}_random_min": min(values), f"{key}_random_max": max(values)}
            table.append({k_: f"{v:.4f}" if isinstance(v, float) else v for k_, v in row.items()})
            print(f"{topic:17s}{layer:7s} " + "  ".join(
                f"{key} {row[key]:.3f} (random {row[key + '_random_mean']:.3f})"
                for key in ("reciprocity", "clustering", "assortativity_r")), flush=True)

    with open(args.out / "network_description.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)
    style()
    plot_degrees(results, args.out / "fig1_degree_distributions.pdf")
    plot_knn(results, args.out / "fig2_knn.pdf")
    plot_comparison(results, args.out / "fig3_real_vs_random.pdf")


if __name__ == "__main__":
    main()
