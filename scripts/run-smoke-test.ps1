$ErrorActionPreference = "Stop"

Write-Host "Checking containers..."
docker compose ps

Write-Host "`nInitializing pgbench dataset (scale 5)..."
docker compose exec -T primary pgbench -U postgres -i -s 5 benchmark

Write-Host "`nTesting asynchronous mode..."
& "$PSScriptRoot/set-mode.ps1" async
docker compose exec -T primary pgbench -U postgres -c 10 -j 2 -T 30 -P 5 -r benchmark

Write-Host "`nTesting synchronous mode..."
& "$PSScriptRoot/set-mode.ps1" sync
docker compose exec -T primary pgbench -U postgres -c 10 -j 2 -T 30 -P 5 -r benchmark

Write-Host "`nSmoke test completed. These are preliminary measurements, not final research results."
