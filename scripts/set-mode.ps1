
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("sync", "async")]
    [string]$Mode
)

function Invoke-SQL {
    param([string]$Sql)

    docker compose exec -T primary psql `
        -U postgres -d benchmark `
        -v ON_ERROR_STOP=1 -c $Sql

    if ($LASTEXITCODE -ne 0) {
        throw "SQL command failed: $Sql"
    }
}

if ($Mode -eq "sync") {
    Invoke-SQL "ALTER SYSTEM SET synchronous_standby_names = 'FIRST 1 (replica)';"
} else {
    Invoke-SQL "ALTER SYSTEM SET synchronous_standby_names = '';"
}

Invoke-SQL "ALTER SYSTEM SET synchronous_commit = 'on';"
Invoke-SQL "SELECT pg_reload_conf();"

$deadline = (Get-Date).AddSeconds(60)

do {
    $state = docker compose exec -T primary psql `
        -U postgres -d benchmark -Atc `
        "SELECT sync_state FROM pg_stat_replication WHERE application_name='replica';"

    if ($LASTEXITCODE -ne 0) {
        throw "Failed to check replication status."
    }

    if ("$state".Trim() -eq $Mode) {
        Write-Host "Replication mode set to $Mode." -ForegroundColor Green
        return
    }

    Start-Sleep -Seconds 2

} while ((Get-Date) -lt $deadline)

throw "Replica did not reach $Mode state."
