$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$VenvPath = Join-Path $ProjectRoot ".venv"
$PythonExe = Join-Path $VenvPath "Scripts\python.exe"

Set-Location $ProjectRoot

if (-not (Test-Path $PythonExe)) {
    Write-Host "Creating virtual environment..."

    $created = $false
    try {
        & py -3.14 -m venv .venv
        $created = $LASTEXITCODE -eq 0
    }
    catch {
        $created = $false
    }

    if (-not $created) {
        Write-Host "Python 3.14 venv failed. Falling back to Python 3.11..."
        & py -3.11 -m venv .venv
    }
}

& $PythonExe -m pip install --upgrade pip
& $PythonExe -m pip install -e ".[build]"

& $PythonExe -m PyInstaller `
    --name "HF Loader" `
    --windowed `
    --noconfirm `
    --clean `
    --paths "src" `
    "src\hf_loader\main.py"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE."
}

Write-Host "Build complete: dist\HF Loader\HF Loader.exe"
