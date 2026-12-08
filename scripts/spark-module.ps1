param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Module,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Arguments
)

# Run a Spark module in the same pinned local Linux container as the Silver job.
$repoRoot = Split-Path -Parent $PSScriptRoot
$imageName = "healthcare-spark:4.3.0"
Push-Location $repoRoot
try {
    & docker build --file Dockerfile.spark --tag $imageName .
    if ($LASTEXITCODE -ne 0) {
        throw "Could not build the local Spark image."
    }
    $mount = "${repoRoot}:/workspace"
    & docker run --rm --network none --hostname healthcare-spark `
        --env SPARK_LOCAL_IP=127.0.0.1 --env SPARK_LOCAL_HOSTNAME=localhost `
        --memory 6g --cpus 4 --volume $mount --workdir /workspace `
        --entrypoint /usr/bin/python3 $imageName -m $Module @Arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
