#!/bin/bash
set -euo pipefail

echo "Waiting for primary PostgreSQL..."
until pg_isready -h primary -p 5432 -U postgres; do
  sleep 2
done

if [ ! -s "$PGDATA/PG_VERSION" ]; then
  echo "Taking initial base backup from primary..."
  mkdir -p "$PGDATA"
  chown -R postgres:postgres "$PGDATA"
  chmod 700 "$PGDATA"
  PGPASSWORD="$PGPASSWORD" gosu postgres pg_basebackup \
    -d "host=primary port=5432 user=replicator password=${PGPASSWORD} application_name=replica" \
    -D "$PGDATA" -Fp -Xs -P -R -C -S replica_slot
  chown -R postgres:postgres "$PGDATA"
fi

exec docker-entrypoint.sh postgres \
  -c hot_standby=on \
  -c primary_slot_name=replica_slot
