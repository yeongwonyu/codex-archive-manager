$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Create .venv and install PyInstaller first: python -m venv .venv"
}

Push-Location $projectRoot
try {
    & $python -m PyInstaller `
        --noconfirm `
        --clean `
        --onefile `
        --windowed `
        --name "CodexArchiveManager" `
        --icon "assets\app-icon.ico" `
        --add-data "assets;assets" `
        --version-file "version_info.txt" `
        "launcher.pyw"

    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE"
    }

    $executable = Join-Path $projectRoot "dist\CodexArchiveManager.exe"
    $hash = Get-FileHash -Algorithm SHA256 -LiteralPath $executable
    Write-Host "Built: $executable"
    Write-Host "SHA256: $($hash.Hash)"
}
finally {
    Pop-Location
}
