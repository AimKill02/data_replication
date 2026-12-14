
import pandas as pd
import matplotlib.pyplot as plt

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

RESULTS = ROOT / "results" / "failure"
GRAPHS = ROOT / "results" / "graphs"

GRAPHS.mkdir(parents=True, exist_ok=True)

df = pd.read_csv(
    RESULTS / "failure_results.csv"
)

summary = df.groupby(
    ["mode", "condition"]
).agg(
    repetitions=("repetition", "count"),
    mean_acknowledged=("acknowledged", "mean"),
    mean_lost=("lost_acknowledged", "mean"),
    max_lost=("lost_acknowledged", "max"),
    mean_loss_rate=("loss_rate_percent", "mean"),
    mean_unconfirmed=("unconfirmed", "mean"),
    mean_ack_during_interruption=(
        "acknowledged_during_interruption", "mean"
    )
).reset_index()

summary.to_csv(
    RESULTS / "failure_summary.csv",
    index=False
)

metrics = [
    (
        "mean_lost",
        "Mean Lost Acknowledged Transactions",
        "Transactions",
        "failure_lost_transactions.png"
    ),
    (
        "mean_loss_rate",
        "Mean Transaction Data Loss Rate",
        "Data Loss (%)",
        "failure_loss_rate.png"
    ),
    (
        "mean_unconfirmed",
        "Mean Unconfirmed Transactions",
        "Transactions",
        "failure_unconfirmed.png"
    )
]

for metric, title, ylabel, filename in metrics:

    pivot = summary.pivot(
        index="condition",
        columns="mode",
        values=metric
    )

    pivot = pivot.reindex(
        ["normal", "interrupted"]
    )

    ax = pivot.plot(
        kind="bar",
        figsize=(9, 5),
        rot=0
    )

    ax.set_title(title)
    ax.set_xlabel("Replication Condition")
    ax.set_ylabel(ylabel)
    ax.grid(axis="y", alpha=0.25)
    ax.legend(title="Replication Mode")

    plt.tight_layout()
    plt.savefig(GRAPHS / filename, dpi=300)
    plt.close()

interrupted = summary[
    summary["condition"] == "interrupted"
]

ax = interrupted.plot(
    x="mode",
    y="mean_ack_during_interruption",
    kind="bar",
    figsize=(9, 5),
    legend=False,
    rot=0
)

ax.set_title(
    "Acknowledged Transactions During Interruption"
)
ax.set_xlabel("Replication Mode")
ax.set_ylabel("Acknowledged Transactions")
ax.grid(axis="y", alpha=0.25)

plt.tight_layout()

plt.savefig(
    GRAPHS / "failure_interruption_availability.png",
    dpi=300
)

plt.close()

print(summary.to_string(index=False))
print("\nGraphs saved to:", GRAPHS)
