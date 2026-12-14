import psycopg
import subprocess
import csv
import time
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "lag_final"
RESULTS.mkdir(parents=True, exist_ok=True)

CLIENTS = [10, 25, 50]
REPETITIONS = 3
DURATION = 30
WARMUP = 15
INTERVAL = 0.5
THREADS = 2

SAMPLE_FIELDS = [
    "mode",
    "clients",
    "repetition",
    "elapsed_seconds",
    "flush_lag_bytes",
    "replay_lag_bytes"
]


def run_command(command):
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True
    )
    return result.stdout.strip()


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


def benchmark_command(clients, duration):
    return [
        "docker", "compose", "exec", "-T",
        "primary",
        "pgbench",
        "-U", "postgres",
        "-c", str(clients),
        "-j", str(THREADS),
        "-T", str(duration),
        "benchmark"
    ]


def get_replication_lag(conn):
    sql = """
        SELECT
            pg_wal_lsn_diff(
                pg_current_wal_lsn(), flush_lsn
            ),
            pg_wal_lsn_diff(
                pg_current_wal_lsn(), replay_lsn
            )
        FROM pg_stat_replication
        WHERE application_name = 'replica'
          AND state = 'streaming';
    """

    with conn.cursor() as cursor:
        cursor.execute(sql)
        row = cursor.fetchone()

    if row is None or any(v is None for v in row):
        raise RuntimeError(
            "Streaming replica not available."
        )

    return int(row[0]), int(row[1])




def run_experiment(mode, clients, repetition):
    set_mode(mode)

    print(
        f"Mode: {mode} | Clients: {clients} | "
        f"Repetition: {repetition}"
    )

    print("Warming up...")
    run_command(benchmark_command(clients, WARMUP))

    samples = []

    log_path = RESULTS / (
        f"{mode}_{clients}_{repetition}.txt"
    )

    with psycopg.connect(
        host="127.0.0.1",
        port=15432,
        dbname="benchmark",
        user="postgres",
        password="postgres_lab_password",
        autocommit=True,
        connect_timeout=5,
        options="-c statement_timeout=3000"
    ) as conn:

        with open(log_path, "w", encoding="utf-8") as log:

            process = subprocess.Popen(
                benchmark_command(clients, DURATION),
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT
            )

            start = time.monotonic()

            try:
                while process.poll() is None:

                    sample_start = time.monotonic()

                    flush_lag, replay_lag = (
                        get_replication_lag(conn)
                    )

                    elapsed = time.monotonic() - start

                    if process.poll() is not None:
                        break

                    samples.append({
                        "mode": mode,
                        "clients": clients,
                        "repetition": repetition,
                        "elapsed_seconds": round(elapsed, 3),
                        "flush_lag_bytes": flush_lag,
                        "replay_lag_bytes": replay_lag
                    })

                    print(
                        f"{elapsed:6.2f}s | "
                        f"Flush: {flush_lag:10,d} B | "
                        f"Replay: {replay_lag:10,d} B"
                    )

                    time.sleep(max(
                        0,
                        INTERVAL - (
                            time.monotonic() - sample_start
                        )
                    ))

            finally:
                return_code = process.wait()

            runtime = time.monotonic() - start

    print(f"Process runtime: {runtime:.2f}s")
    print(f"Samples collected: {len(samples)}")

    if return_code != 0:
        raise RuntimeError(
            f"pgbench failed. Check {log_path}"
        )

    minimum_samples = int(
        DURATION / INTERVAL * 0.8
    )

    if len(samples) < minimum_samples:
        raise RuntimeError(
            f"Incomplete sampling: "
            f"{len(samples)} samples collected."
        )

    if samples[-1]["elapsed_seconds"] < DURATION - 2:
        raise RuntimeError(
            "Insufficient sampling duration."
        )

    return samples


def summarize(samples):
    flush_values = [
        s["flush_lag_bytes"] for s in samples
    ]

    replay_values = [
        s["replay_lag_bytes"] for s in samples
    ]

    return {
        "mode": samples[0]["mode"],
        "clients": samples[0]["clients"],
        "repetition": samples[0]["repetition"],
        "sample_count": len(samples),
        "mean_flush_lag_bytes": round(
            statistics.mean(flush_values), 2
        ),
        "max_flush_lag_bytes": max(flush_values),
        "mean_replay_lag_bytes": round(
            statistics.mean(replay_values), 2
        ),
        "max_replay_lag_bytes": max(replay_values)
    }


def main():
    samples_path = RESULTS / "samples.csv"
    summary_path = RESULTS / "summary.csv"

    if samples_path.exists() or summary_path.exists():
        raise FileExistsError(
            "Previous lag results exist. Back them up "
            "before running another experiment."
        )

    summary_fields = [
        "mode",
        "clients",
        "repetition",
        "sample_count",
        "mean_flush_lag_bytes",
        "max_flush_lag_bytes",
        "mean_replay_lag_bytes",
        "max_replay_lag_bytes"
    ]

    total = len(CLIENTS) * REPETITIONS * 2
    completed = 0

    with (
        open(samples_path, "w", newline="") as sample_file,
        open(summary_path, "w", newline="") as summary_file
    ):
        sample_writer = csv.DictWriter(
            sample_file,
            fieldnames=SAMPLE_FIELDS
        )

        summary_writer = csv.DictWriter(
            summary_file,
            fieldnames=summary_fields
        )

        sample_writer.writeheader()
        summary_writer.writeheader()

        for clients in CLIENTS:
            for repetition in range(1, REPETITIONS + 1):

                modes = (
                    ["async", "sync"]
                    if repetition % 2 == 1
                    else ["sync", "async"]
                )

                for mode in modes:

                    print(
                        f"\nExperiment {completed + 1}/{total}"
                    )

                    samples = run_experiment(
                        mode,
                        clients,
                        repetition
                    )

                    summary = summarize(samples)

                    sample_writer.writerows(samples)
                    summary_writer.writerow(summary)

                    sample_file.flush()
                    summary_file.flush()

                    completed += 1

                    print("\nExperiment summary:")
                    for key, value in summary.items():
                        print(f"{key}: {value}")

                    print(
                        f"Completed: {completed}/{total}"
                    )

                    time.sleep(3)

    print("\nReplication lag experiment completed.")
    print(f"Samples: {samples_path}")
    print(f"Summary: {summary_path}")


if __name__ == "__main__":
    main()
