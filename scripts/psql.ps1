param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$SqlFile
)

# Run a repository SQL script using credentials held only in the ignored .env.
$repoRoot = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $repoRoot ".env"
foreach ($name in @("DATABASE_HOST", "DATABASE_PORT", "DATABASE_USER", "DATABASE_PASSWORD", "DATABASE_NAME")) {
    $line = Get-Content -LiteralPath $envFile | Where-Object { $_.StartsWith("$name=") } | Select-Object -First 1
    if (-not $line) { throw "Required database setting $name is missing from .env." }
    [Environment]::SetEnvironmentVariable($name, $line.Substring($name.Length + 1), "Process")
}
$env:PGPASSWORD = $env:DATABASE_PASSWORD
$psql = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" |
    Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
Push-Location $repoRoot
try {
    & $psql --no-psqlrc -h $env:DATABASE_HOST -p $env:DATABASE_PORT -U $env:DATABASE_USER `
        -d $env:DATABASE_NAME --file $SqlFile
    exit $LASTEXITCODE
}
finally {
    Pop-Location
    foreach ($name in @("DATABASE_HOST", "DATABASE_PORT", "DATABASE_USER", "DATABASE_PASSWORD", "DATABASE_NAME", "PGPASSWORD")) {
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
}
