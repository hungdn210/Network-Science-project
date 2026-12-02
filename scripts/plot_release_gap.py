"""Draw the v3 release-gap figure from the aggregate audit JSON."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter


def plot(summary, output):
    monthly = summary["monthly_by_csv_date"]
    labels = [month for month in monthly if month != "undated"]
    rows = [monthly[month] for month in labels]
    totals = summary["csv_reconciliation"]
    overall = totals["csv_only"] / totals["csv"]
    positions = range(len(labels))
    fig, axes = plt.subplots(2, 1, figsize=(9.2, 5.5), sharex=True, layout="constrained")
    axes[0].bar(positions, [row["csv_rows"] / 1e6 for row in rows], color="#315f78")
    axes[0].set_ylabel("CSV rows (millions)")
    axes[0].set_title("Interaction coverage across the Failla–Rossetti v3 release", loc="left")
    axes[1].plot(positions, [row["csv_only_share"] for row in rows], color="#854127",
                 marker="o", linewidth=1.7, markersize=4)
    axes[1].axhline(overall, color="#666666", linestyle="--", label=f"Overall share ({overall:.2%})")
    axes[1].yaxis.set_major_formatter(PercentFormatter(xmax=1))
    axes[1].set(ylabel="CSV-only share", xlabel="Month of the date recorded in the CSV")
    axes[1].set_xticks(list(positions), labels, rotation=35, ha="right")
    axes[1].legend(loc="best", frameon=False)
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#dedede", linewidth=.6)
        ax.set_axisbelow(True)
    fig.savefig(output, dpi=180)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = json.loads(args.summary.read_text(encoding="utf-8"))
    plot(data, args.output)


if __name__ == "__main__":
    main()
