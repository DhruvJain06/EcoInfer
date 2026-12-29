# EcoInfer setup for Windows: finds or installs Python, then installs packages and downloads everything.
$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot

function Get-PythonCmd {
    foreach ($c in @("py", "python")) {
        try {
            $v = & $c --version 2>&1
            if ($LASTEXITCODE -eq 0 -and "$v" -match "Python 3\.(1[0-9])") { return $c }
        } catch {}
    }
    return $null
}

Write-Host "=== EcoInfer setup ===" -ForegroundColor Cyan
$py = Get-PythonCmd
if (-not $py) {
    Write-Host "Python 3.10+ not found. Installing Python 3.12 with winget (accept any prompts)..." -ForegroundColor Yellow
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
    $py = Get-PythonCmd
    if (-not $py) {
        Write-Host "Could not install Python automatically." -ForegroundColor Red
        Write-Host "Install Python 3.12 from python.org (tick 'Add python.exe to PATH'), then run SETUP_FIRST.bat again."
        exit 1
    }
}
Write-Host "Using Python: $(& $py --version)"
& $py ecoinfer.py run setup
if ($LASTEXITCODE -ne 0) {
    Write-Host "Setup finished with problems (see messages above). Missing models can be downloaded manually: README_WINDOWS.md" -ForegroundColor Yellow
} else {
    Write-Host "Setup complete." -ForegroundColor Green
}
Write-Host ""
Write-Host "NEXT: double-click START_POWER_SENSOR.bat, then in LibreHardwareMonitor:" -ForegroundColor Cyan
Write-Host "  1. accept the PawnIO driver prompt   2. Options -> Remote Web Server -> Run   3. Options -> Update Interval -> smallest"
Write-Host "Then double-click RUN_AUTOPILOT.bat"
