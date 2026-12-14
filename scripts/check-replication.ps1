Write-Host "`nPrimary replication status:"
docker compose exec -T primary psql -U postgres -d benchmark -c "SELECT application_name, state, sync_state, sent_lsn, write_lsn, flush_lsn, replay_lsn FROM pg_stat_replication;"

Write-Host "`nReplica recovery status:"
docker compose exec -T replica psql -U postgres -d benchmark -c "SELECT pg_is_in_recovery(), pg_last_wal_receive_lsn(), pg_last_wal_replay_lsn();"
