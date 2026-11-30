# Start FinAle Bencosme in Docker (Windows PowerShell). Idempotent: safe to run repeatedly.
#
# Usage: .\scripts\start_windows.ps1 [-Build] [-NoOpen] [-Port 8000]
#   -Build   rebuild the image even if it already exists
#   -NoOpen  don't open the browser
param(
    [switch]$Build,
    [switch]$NoOpen,
    [int]$Port = 8000
)

# 'Continue' (not 'Stop'): in Windows PowerShell 5.1, native-command stderr would
# otherwise become terminating errors. Exit codes are checked explicitly instead.
$ErrorActionPreference = 'Continue'

$Image = 'finally'
$Container = 'finally'
$Volume = 'finally-data'
$Url = "http://localhost:$Port"

$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error 'docker is not installed or not on PATH.'
    exit 1
}
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Error 'The Docker daemon is not running. Start Docker Desktop and retry.'
    exit 1
}

# Build the image if missing or if -Build was passed
docker image inspect $Image *> $null
if ($Build -or $LASTEXITCODE -ne 0) {
    Write-Host "Building image '$Image'..."
    docker build -t $Image .
    if ($LASTEXITCODE -ne 0) { Write-Error 'docker build failed.'; exit 1 }
}

# Already running? Nothing to do (unless we just rebuilt, then restart it).
$running = docker ps -q -f "name=^$Container$"
if ($running) {
    if ($Build) {
        Write-Host "Restarting container '$Container' with the new image..."
        docker rm -f $Container | Out-Null
    } else {
        Write-Host "FinAle Bencosme is already running at $Url"
        exit 0
    }
}

# Remove a stopped container with the same name
$existing = docker ps -aq -f "name=^$Container$"
if ($existing) {
    docker rm $Container | Out-Null
}

$runArgs = @('run', '-d', '--name', $Container, '-v', "${Volume}:/app/db", '-p', "${Port}:8000")
if (Test-Path (Join-Path $RootDir '.env')) {
    $runArgs += @('--env-file', '.env')
} else {
    Write-Warning 'No .env file found. Copy .env.example to .env and set OPENROUTER_API_KEY (or LLM_MOCK=true) to enable AI chat.'
}
$runArgs += $Image

docker @runArgs | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Error 'docker run failed.'; exit 1 }

Write-Host "FinAle Bencosme is starting at $Url"

if (-not $NoOpen) {
    Start-Process $Url
}
