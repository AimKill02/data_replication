
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "results" / "raw"
GRAPHS = ROOT / "results" / "graphs"

GRAPHS.mkdir(parents=True, exist_ok=True)

df = pd.read_csv(RAW / "benchmark_results.csv")

summary = df.groupby(["mode", "clients"]).agg(
    mean_tps=("tps", "mean"),
    std_tps=("tps", "std"),
    mean_latency=("latency_ms", "mean"),
    std_latency=("latency_ms", "std")
).reset_index()

summary.to_csv(
    RAW / "summary_results.csv",
    index=False
)

metrics = [
    (
        "mean_tps",
        "std_tps",
        "Transaction Throughput",
        "Transactions per second",
        "throughput.png"
    ),
    (
        "mean_latency",
        "std_latency",
        "Average Transaction Latency",
        "Latency (ms)",
        "latency.png"
    )
]

for metric, error, title, ylabel, filename in metrics:
    fig, ax = plt.subplots(figsize=(9, 5))

    for mode in ["async", "sync"]:
        data = summary[summary["mode"] == mode]

        ax.errorbar(
            data["clients"],
            data[metric],
            yerr=data[error].fillna(0),
            marker="o",
            capsize=5,
            linewidth=2,
            label=mode.upper()
        )

    ax.set_title(title)
    ax.set_xlabel("Concurrent Clients")
    ax.set_ylabel(ylabel)
    ax.set_xticks(sorted(df["clients"].unique()))
    ax.grid(alpha=0.25)
    ax.legend()

    fig.tight_layout()
    fig.savefig(GRAPHS / filename, dpi=300)
    plt.close(fig)

print(summary.to_string(index=False))
print("\nGraphs saved to:", GRAPHS)
