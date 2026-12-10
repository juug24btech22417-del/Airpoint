# Build the Windows executable with PyInstaller.
# Usage: powershell -ExecutionPolicy Bypass -File scripts/build_exe.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "No venv found. Run scripts/setup.ps1 first." -ForegroundColor Red
    exit 1
}

& $python -m pip install pyinstaller
if ($LASTEXITCODE -ne 0) { exit 1 }

Write-Host "Running tests before packaging..." -ForegroundColor Cyan
& $python -m pytest -q
if ($LASTEXITCODE -ne 0) {
    Write-Host "Tests failed - not packaging." -ForegroundColor Red
    exit 1
}

Write-Host "Building dist/Airpoint ..." -ForegroundColor Cyan
& $python -m PyInstaller airpoint.spec --noconfirm
if ($LASTEXITCODE -ne 0) { exit 1 }

Write-Host ""
Write-Host "Built: dist\Airpoint\Airpoint.exe" -ForegroundColor Green
Write-Host "Next: open installer/airpoint.iss in Inno Setup 6 and compile,"
Write-Host "or run:  iscc installer\airpoint.iss"
