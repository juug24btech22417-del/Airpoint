# Airpoint setup: create the venv, install dependencies, fetch models.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$python = "py"
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { $python = "python" }

Write-Host "Checking Python..." -ForegroundColor Cyan
& $python -3.11 --version
if ($LASTEXITCODE -ne 0) {
    Write-Host "Python 3.11 is required (MediaPipe has no wheels for 3.13+)." -ForegroundColor Red
    Write-Host "Install it from https://www.python.org/downloads/ and re-run this script."
    exit 1
}

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment..." -ForegroundColor Cyan
    & $python -3.11 -m venv .venv
}

Write-Host "Installing dependencies (this downloads ~250 MB once)..." -ForegroundColor Cyan
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
& ".\.venv\Scripts\python.exe" -m pip install pytest pytest-qt

Write-Host "Downloading AI models..." -ForegroundColor Cyan
& ".\.venv\Scripts\python.exe" -m airpoint.main --download-models

Write-Host ""
Write-Host "Setup complete. Start Airpoint with:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\python.exe -m airpoint.main"
Write-Host "or:  powershell -ExecutionPolicy Bypass -File scripts/run.ps1"
