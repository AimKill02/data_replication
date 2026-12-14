
import subprocess
import csv
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "raw"
RESULTS.mkdir(parents=True, exist_ok=True)

CLIENTS = [10, 25, 50]
REPETITIONS = 3
DURATION = 60
WARMUP = 15
THREADS = 2


def run_command(command):
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True
    )
    return result.stdout + result.stderr


def set_mode(mode):
    print(f"\nSwitching to {mode} replication...")

    output = run_command([
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-File", str(ROOT / "scripts" / "set-mode.ps1"),
        mode
    ])

    print(output)


def benchmark(clients, duration):
    return run_command([
        "docker", "compose", "exec", "-T",
        "primary",
        "pgbench",
        "-U", "postgres",
        "-c", str(clients),
        "-j", str(THREADS),
        "-T", str(duration),
        "-r",
        "benchmark"
    ])


def extract_metrics(output):
    patterns = {
        "tps": r"^tps = ([\d.]+)",
        "latency_ms": r"latency average = ([\d.]+)",
        "latency_stddev_ms": r"latency stddev = ([\d.]+)",
        "transactions": r"number of transactions actually processed: (\d+)"
    }

    metrics = {}

    for key, pattern in patterns.items():
        match = re.search(pattern, output, re.MULTILINE)
        metrics[key] = float(match.group(1)) if match else None

    for key in ["tps", "latency_ms", "transactions"]:
        if metrics[key] is None:
            raise ValueError(f"Missing benchmark metric: {key}")

    return metrics


def main():
    csv_path = RESULTS / "benchmark_results.csv"

    if csv_path.exists():
        raise FileExistsError(
            "Results already exist. Rename the previous CSV "
            "before starting a new experiment."
        )

    fields = [
        "mode",
        "clients",
        "repetition",
        "tps",
        "latency_ms",
        "latency_stddev_ms",
        "transactions"
    ]

    completed = 0
    total = len(CLIENTS) * REPETITIONS * 2

    with open(csv_path, "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()

        for clients in CLIENTS:
            for repetition in range(1, REPETITIONS + 1):

                modes = (
                    ["async", "sync"]
                    if repetition % 2 == 1
                    else ["sync", "async"]
                )

                for mode in modes:
                    set_mode(mode)

                    print(
                        f"\nTest {completed + 1}/{total}: "
                        f"{mode}, {clients} clients, "
                        f"repetition {repetition}"
                    )

                    print("Warming up...")
                    benchmark(clients, WARMUP)

                    print("Running benchmark...")
                    output = benchmark(clients, DURATION)

                    log_path = RESULTS / (
                        f"{mode}_{clients}_{repetition}.txt"
                    )
                    log_path.write_text(output, encoding="utf-8")

                    metrics = extract_metrics(output)

                    writer.writerow({
                        "mode": mode,
                        "clients": clients,
                        "repetition": repetition,
                        **metrics
                    })

                    file.flush()
                    completed += 1

                    print(output)
                    print(f"Completed: {completed}/{total}")

                    time.sleep(3)

    print(f"\nExperiment completed!")
    print(f"Results saved to: {csv_path}")


if __name__ == "__main__":
    main()
