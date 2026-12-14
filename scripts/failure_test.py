
import subprocess
import psycopg
import threading
import time
import csv
import uuid

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "failure"

RESULTS.mkdir(parents=True, exist_ok=True)

REPETITIONS = 3
WRITERS = 4
DURATION = 10
INTERRUPTION_DURATION = 5

PRIMARY_PORT = 15432
REPLICA_PORT = 15433

DB_CONFIG = {
    "host": "127.0.0.1",
    "dbname": "benchmark",
    "user": "postgres",
    "password": "postgres_lab_password",
    "autocommit": True,
    "connect_timeout": 5
}


def run_command(command):
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True
    )

    return result.stdout.strip()


def connect(port):
    return psycopg.connect(
        port=port,
        **DB_CONFIG
    )


def set_mode(mode):
    print(f"Setting replication mode: {mode}")

    print(run_command([
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-File",
        str(ROOT / "scripts" / "set-mode.ps1"),
        mode
    ]))


def setup_table():
    with connect(PRIMARY_PORT) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS durability_test (
                experiment_id TEXT NOT NULL,
                transaction_id TEXT PRIMARY KEY,
                created_at TIMESTAMPTZ DEFAULT NOW()
            );
        """)


def wait_for_replication(timeout=120):
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        try:
            with connect(PRIMARY_PORT) as conn:
                row = conn.execute("""
                    SELECT state
                    FROM pg_stat_replication
                    WHERE application_name = 'replica';
                """).fetchone()

                if row and row[0] == "streaming":
                    print("Replication restored.")
                    return

        except psycopg.Error:
            pass

        time.sleep(2)

    raise RuntimeError(
        "Replication did not recover."
    )


def wait_for_replay(timeout=60):
    deadline = time.monotonic() + timeout
    stable = 0
    previous = None

    with connect(REPLICA_PORT) as conn:
        while time.monotonic() < deadline:

            row = conn.execute("""
                SELECT
                    pg_last_wal_receive_lsn(),
                    pg_last_wal_replay_lsn();
            """).fetchone()

            received, replayed = row

            if (
                received is not None
                and received == replayed
                and row == previous
            ):
                stable += 1
            else:
                stable = 0

            if stable >= 3:
                return

            previous = row
            time.sleep(1)

    raise RuntimeError(
        "Replica WAL replay did not settle."
    )


def writer(
    experiment_id,
    acknowledged,
    attempted,
    lock,
    stop_event,
    errors
):
    try:
        with connect(PRIMARY_PORT) as conn:

            while not stop_event.is_set():

                transaction_id = str(uuid.uuid4())

                with lock:
                    attempted.add(transaction_id)

                conn.execute("""
                    INSERT INTO durability_test (
                        experiment_id,
                        transaction_id
                    )
                    VALUES (%s, %s);
                """, (
                    experiment_id,
                    transaction_id
                ))

                with lock:
                    acknowledged.add(transaction_id)

    except psycopg.Error as exc:
        with lock:
            errors.append(str(exc))


def get_surviving_transactions(experiment_id):
    with connect(REPLICA_PORT) as conn:

        rows = conn.execute("""
            SELECT transaction_id
            FROM durability_test
            WHERE experiment_id = %s;
        """, (experiment_id,)).fetchall()

    return {row[0] for row in rows}


def crash_primary():
    print("Simulating primary crash...")

    run_command([
        "docker", "compose",
        "kill", "-s", "SIGKILL",
        "primary"
    ])


def restart_primary():
    print("Restarting primary...")

    run_command([
        "docker", "compose",
        "start", "primary"
    ])

    wait_for_replication()


def run_experiment(mode, condition, repetition):

    experiment_id = (
        f"{mode}_{condition}_{repetition}_"
        f"{uuid.uuid4().hex[:8]}"
    )

    print("\n" + "=" * 60)
    print(f"Experiment: {experiment_id}")
    print("=" * 60)

    set_mode(mode)

    acknowledged = set()
    attempted = set()
    errors = []

    lock = threading.Lock()
    stop_event = threading.Event()

    threads = []

    replica_paused = False
    primary_crashed = False

    try:

        for _ in range(WRITERS):

            thread = threading.Thread(
                target=writer,
                args=(
                    experiment_id,
                    acknowledged,
                    attempted,
                    lock,
                    stop_event,
                    errors
                ),
                daemon=True
            )

            thread.start()
            threads.append(thread)

        print("Generating transactions...")
        time.sleep(DURATION)

        if condition == "interrupted":

            print("Pausing replica container...")

            run_command([
                "docker", "pause",
                "pg-replica"
            ])

            replica_paused = True

            with lock:
                before_interruption = len(acknowledged)

            print(
                f"Acknowledged before interruption: "
                f"{before_interruption}"
            )

            time.sleep(INTERRUPTION_DURATION)

            with lock:
                after_interruption = len(acknowledged)

            print(
                f"Acknowledged during interruption: "
                f"{after_interruption - before_interruption}"
            )

        else:
            before_interruption = None
            after_interruption = None

        stop_event.set()

        crash_primary()
        primary_crashed = True

        for thread in threads:
            thread.join(timeout=15)

        if any(t.is_alive() for t in threads):
            raise RuntimeError(
                "A writer did not terminate."
            )

        if replica_paused:

            print("Resuming replica...")

            run_command([
                "docker", "unpause",
                "pg-replica"
            ])

            replica_paused = False

        print("Waiting for available WAL replay...")
        wait_for_replay()

        surviving = get_surviving_transactions(
            experiment_id
        )

        surviving_acknowledged = (
            acknowledged & surviving
        )

        lost = acknowledged - surviving

        unconfirmed = attempted - acknowledged

        unconfirmed_surviving = (
            unconfirmed & surviving
        )

        ack_count = len(acknowledged)

        loss_rate = (
            len(lost) / ack_count * 100
            if ack_count else None
        )

        result = {
            "experiment_id": experiment_id,
            "mode": mode,
            "condition": condition,
            "repetition": repetition,
            "attempted": len(attempted),
            "acknowledged": ack_count,
            "surviving_acknowledged": len(
                surviving_acknowledged
            ),
            "lost_acknowledged": len(lost),
            "unconfirmed": len(unconfirmed),
            "unconfirmed_surviving": len(
                unconfirmed_surviving
            ),
            "loss_rate_percent": loss_rate,
            "acknowledged_during_interruption": (
                after_interruption - before_interruption
                if condition == "interrupted"
                else None
            )
        }

        # Preserve individual transaction evidence.
        evidence_path = RESULTS / (
            f"{experiment_id}_transactions.csv"
        )

        with open(
            evidence_path,
            "w",
            newline="",
            encoding="utf-8"
        ) as file:

            writer_csv = csv.writer(file)

            writer_csv.writerow([
                "transaction_id",
                "acknowledged",
                "survived"
            ])

            for transaction_id in sorted(attempted):

                writer_csv.writerow([
                    transaction_id,
                    transaction_id in acknowledged,
                    transaction_id in surviving
                ])

        print("\nExperiment result:")

        for key, value in result.items():
            print(f"{key}: {value}")

        return result

    finally:

        stop_event.set()

        if replica_paused:
            run_command([
                "docker", "unpause",
                "pg-replica"
            ])

        if primary_crashed:
            restart_primary()

        for thread in threads:
            thread.join(timeout=15)


def main():

    output_path = RESULTS / "failure_results.csv"

    if output_path.exists():
        raise FileExistsError(
            "Previous failure results exist. "
            "Back them up before running again."
        )

    wait_for_replication()
    set_mode("async")
    setup_table()

    fields = [
        "experiment_id",
        "mode",
        "condition",
        "repetition",
        "attempted",
        "acknowledged",
        "surviving_acknowledged",
        "lost_acknowledged",
        "unconfirmed",
        "unconfirmed_surviving",
        "loss_rate_percent",
        "acknowledged_during_interruption"
    ]

    completed = 0
    total = REPETITIONS * 2 * 2

    with open(
        output_path,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        csv_writer = csv.DictWriter(
            file,
            fieldnames=fields
        )

        csv_writer.writeheader()

        for condition in ["normal", "interrupted"]:

            for repetition in range(
                1, REPETITIONS + 1
            ):

                modes = (
                    ["async", "sync"]
                    if repetition % 2 == 1
                    else ["sync", "async"]
                )

                for mode in modes:

                    print(
                        f"\nExperiment "
                        f"{completed + 1}/{total}"
                    )

                    result = run_experiment(
                        mode,
                        condition,
                        repetition
                    )

                    csv_writer.writerow(result)
                    file.flush()

                    completed += 1

                    print(
                        f"Completed: {completed}/{total}"
                    )

                    time.sleep(5)

    set_mode("async")

    print("\nFailure experiments completed.")
    print(f"Results: {output_path}")


if __name__ == "__main__":
    main()
