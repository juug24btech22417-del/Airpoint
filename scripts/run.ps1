# Start Airpoint. Usage: powershell -ExecutionPolicy Bypass -File scripts/run.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "No venv found. Run scripts/setup.ps1 first." -ForegroundColor Red
    exit 1
}
& $python -m airpoint.main @args
