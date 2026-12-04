# build.ps1 — Build standalone Migi Windows desktop application using PyInstaller.
# Usage: powershell -ExecutionPolicy Bypass -File .\build.ps1

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " BUILDING MIGI STANDALONE APPLICATION   " -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "Error: Virtual environment python not found at $VenvPython" -ForegroundColor Red
    exit 1
}

$SpecFile = Join-Path $PSScriptRoot "migi.spec"
if (-not (Test-Path $SpecFile)) {
    Write-Host "Error: migi.spec not found." -ForegroundColor Red
    exit 1
}

Write-Host "Running PyInstaller (onedir, windowed)..." -ForegroundColor Yellow
& $VenvPython -m PyInstaller --noconfirm --clean $SpecFile

if ($LASTEXITCODE -ne 0) {
    Write-Host "PyInstaller build failed with exit code $LASTEXITCODE" -ForegroundColor Red
    exit $LASTEXITCODE
}

$OutputDir = Join-Path $PSScriptRoot "dist\Migi"
$ExePath = Join-Path $OutputDir "Migi.exe"

if (Test-Path $ExePath) {
    Write-Host "`nBUILD SUCCESSFUL!" -ForegroundColor Green
    Write-Host "Output executable: $ExePath" -ForegroundColor Green
    Write-Host "Size: $([math]::round((Get-Item $ExePath).Length / 1MB, 2)) MB" -ForegroundColor Gray
    
    # Sanity checks on excluded files
    $LeakedDb = Join-Path $OutputDir "data\migi.db"
    $LeakedEnv = Join-Path $OutputDir ".env"
    if (Test-Path $LeakedDb) {
        Remove-Item -Force $LeakedDb
        Write-Host "Removed user database from output bundle." -ForegroundColor Yellow
    }
    if (Test-Path $LeakedEnv) {
        Remove-Item -Force $LeakedEnv
        Write-Host "Removed .env secret from output bundle." -ForegroundColor Yellow
    }
    
    Write-Host "`nTo run the packaged application:" -ForegroundColor Cyan
    Write-Host "  Start-Process '$ExePath'" -ForegroundColor White
} else {
    Write-Host "Error: Output binary $ExePath not found." -ForegroundColor Red
    exit 1
}
