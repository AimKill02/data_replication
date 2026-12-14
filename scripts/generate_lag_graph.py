
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "lag_final"
GRAPHS = ROOT / "results" / "graphs"

GRAPHS.mkdir(parents=True, exist_ok=True)

df = pd.read_csv(RESULTS / "summary.csv")

summary = df.groupby(["mode", "clients"]).agg(
    mean_flush_lag=("mean_flush_lag_bytes", "mean"),
    std_flush_lag=("mean_flush_lag_bytes", "std"),
    max_flush_lag=("max_flush_lag_bytes", "max"),
    mean_replay_lag=("mean_replay_lag_bytes", "mean"),
    std_replay_lag=("mean_replay_lag_bytes", "std"),
    max_replay_lag=("max_replay_lag_bytes", "max")
).reset_index()

summary.to_csv(
    RESULTS / "aggregated_summary.csv",
    index=False
)

metrics = [
    (
        "mean_flush_lag",
        "std_flush_lag",
        "Mean WAL Flush Lag",
        "flush_lag.png"
    ),
    (
        "mean_replay_lag",
        "std_replay_lag",
        "Mean WAL Replay Lag",
        "replay_lag.png"
    ),
    (
        "max_flush_lag",
        None,
        "Maximum Observed WAL Flush Lag",
        "max_flush_lag.png"
    ),
    (
        "max_replay_lag",
        None,
        "Maximum Observed WAL Replay Lag",
        "max_replay_lag.png"
    )
]

for metric, error, title, filename in metrics:

    fig, ax = plt.subplots(figsize=(9, 5))

    for mode in ["async", "sync"]:

        data = summary[
            summary["mode"] == mode
        ].sort_values("clients")

        y = data[metric] / 1024

        yerr = (
            data[error] / 1024
            if error is not None
            else None
        )

        ax.errorbar(
            data["clients"],
            y,
            yerr=yerr,
            marker="o",
            linewidth=2,
            capsize=5,
            label=mode.upper()
        )

    ax.set_title(title)
    ax.set_xlabel("Concurrent Clients")
    ax.set_ylabel("Replication Lag (KiB)")
    ax.set_xticks(sorted(df["clients"].unique()))
    ax.grid(alpha=0.25)
    ax.legend()

    fig.tight_layout()
    fig.savefig(GRAPHS / filename, dpi=300)
    plt.close(fig)

print(summary.to_string(index=False))
print("\nGraphs saved to:", GRAPHS)
