param(
    [Parameter(Position = 0)]
    [ValidateSet("debug", "run", "test", "build", "snapshot", "docs")]
    [string]$Action = "build",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$DbtArguments
)

# Read only the local dbt settings needed by the profile; never echo secrets.
$repoRoot = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $repoRoot ".env"
if (-not (Test-Path -LiteralPath $envFile)) {
    throw "Local .env is missing. Configure the database connection first."
}
foreach ($name in @("DATABASE_HOST", "DATABASE_PORT", "DATABASE_USER", "DATABASE_PASSWORD", "DATABASE_NAME")) {
    $line = Get-Content -LiteralPath $envFile | Where-Object { $_.StartsWith("$name=") } | Select-Object -First 1
    if (-not $line) { throw "Required dbt setting $name is missing from .env." }
    [Environment]::SetEnvironmentVariable($name, $line.Substring($name.Length + 1), "Process")
}
$dbt = Join-Path $repoRoot ".venv\Scripts\dbt.exe"
Push-Location $repoRoot
try {
    if ($Action -eq "snapshot") {
        $months = Import-Csv "data\postgres-csv\dev-faulted-v2\patients.csv" |
            Select-Object -ExpandProperty snapshot_month -Unique |
            Sort-Object
        foreach ($month in $months) {
            $variables = "{snapshot_month: '$month'}"
            & $dbt snapshot --profiles-dir $repoRoot --vars $variables
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
    }
    elseif ($Action -eq "docs") {
        & $dbt docs generate --profiles-dir $repoRoot
    }
    else {
        & $dbt $Action --profiles-dir $repoRoot @DbtArguments
    }
    exit $LASTEXITCODE
}
finally {
    Pop-Location
    foreach ($name in @("DATABASE_HOST", "DATABASE_PORT", "DATABASE_USER", "DATABASE_PASSWORD", "DATABASE_NAME")) {
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
}
