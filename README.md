# Sync vs Async Data Replication in PostgreSQL

Distributed Systems final project — Ben Rui Avellino and Kevin Jonathan Saerang.

## Overview

A PostgreSQL 17 primary and physical streaming standby compare throughput, latency, WAL backlog and acknowledged transaction survival. Both containers run on one Windows 11 host using Docker Desktop. This is a local laboratory, not a production deployment.

## Requirements

- Docker Desktop with Linux containers, PowerShell, Python 3
- Python packages: `python -m pip install pandas matplotlib "psycopg[binary]"`
- Final versions of the scripts developed during the project (the original starter ZIP alone is insufficient).

## Setup

In the project root, configure the primary port mapping as `127.0.0.1:15432:5432` and replica as `127.0.0.1:15433:5432`. The Python monitoring and failure scripts must use those host ports. Internal PostgreSQL connections continue using port 5432.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
docker compose up -d
docker compose ps
.\scripts\check-replication.ps1
```

Check that application_name is `replica`, state is `streaming`, and the standby is in recovery. Initialize only on a fresh lab database (this replaces existing pgbench tables):

```powershell
docker compose exec -T primary pgbench -U postgres -i -s 5 benchmark
```

Use the lab credentials configured in Compose; never reuse them in production or publish real secrets.

## Replication modes

```powershell
.\scripts\set-mode.ps1 async
.\scripts\check-replication.ps1
.\scripts\set-mode.ps1 sync
.\scripts\check-replication.ps1
```

The corrected mode script issues each ALTER SYSTEM separately, reloads configuration, and verifies sync_state. Both modes use synchronous_commit=on; synchronous_standby_names is empty for async and `FIRST 1 (replica)` for sync. Synchronous acknowledgement waits for standby WAL flush, not replay.

## Run experiments

Use fresh output directories or archive previous outputs first. Keep pilots separate.

```powershell
python scripts/run_benchmark.py
python scripts/generate_graphs.py
python scripts/replication_lag.py
python scripts/generate_lag_graphs.py
python scripts/failure_test.py
python scripts/generate_failure_graphs.py
```

| Experiment | Settings | Final runs |
|---|---|---:|
| Performance | 10/25/50 clients, 2 threads, 15 s warm-up, 60 s measurement, 3 repeats | 18 |
| WAL backlog | Same client levels, 15 s warm-up, 30 s measurement, 0.5 s sampling, 3 repeats | 18 |
| Failure | 4 writers, 10 s workload, normal or 5 s additional standby pause, 3 repeats | 12 |

Lag sampling uses a persistent Psycopg connection. The failure script uses a separate durability_test table, unique IDs, client-side acknowledgement tracking, primary SIGKILL and standby inspection before primary restart. Run only against the dedicated lab: the failure script deliberately stops the primary and pauses the standby.

## Expected repository layout

```text
 docker-compose.yml
 requirements.txt
 primary/init-replication.sh
 replica/setup-replica.sh
 scripts/
   check-replication.ps1
   set-mode.ps1
   run-smoke-test.ps1
   run_benchmark.py
   generate_graphs.py
   replication_lag.py
   generate_lag_graphs.py
   failure_test.py
   generate_failure_graphs.py
 results/
   raw/benchmark_results.csv
   lag_final/samples.csv
   lag_final/summary.csv
   lag_final/aggregated_summary.csv
   failure/failure_results.csv
   failure/failure_summary.csv
   failure/*_transactions.csv
   graphs/
```

Confirm actual graph and summary paths against your local scripts. The final local scripts and repository tree were not supplied in full, so this layout is a documentation target, not an audited inventory.

## Results

| Metric | Async | Sync |
|---|---:|---:|
| Mean TPS | 944.36 | 602.00 |
| Mean latency (ms) | 29.66 | 46.32 |
| Mean flush backlog (KiB) | 1.87 | 2.27 |
| Mean replay backlog (KiB) | 2.25 | 2.61 |
| Mean interrupted failure loss rate | 1.615% | 0% |
| Mean acknowledgements during interruption | 5661.33 | 0 |

The asynchronous interrupted runs had 706 missing acknowledged transactions out of 49,650 acknowledgements (pooled rate 1.422%). Missing means absent on the surviving standby before primary recovery, not necessarily permanently destroyed. No actual failover was tested. Results are descriptive and specific to this environment.

## Recovery and shutdown

If a failure run stops unexpectedly, inspect container status. Unpause the replica if paused and start the primary if stopped:

```powershell
docker compose ps
docker unpause pg-replica
docker compose start primary
.\scripts\check-replication.ps1
```

Stop the lab without deleting volumes: `docker compose down`. Do not use `docker compose down -v` unless intentionally destroying all lab data.

## References

- https://www.postgresql.org/docs/17/warm-standby.html
- https://www.postgresql.org/docs/17/runtime-config-wal.html
- https://www.postgresql.org/docs/17/monitoring-stats.html
- https://www.postgresql.org/docs/17/pgbench.html
