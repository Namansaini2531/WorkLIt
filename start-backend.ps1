$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment..."
    python -m venv .venv
}

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example"
}

Write-Host "Starting Worklet FastAPI backend on http://127.0.0.1:8000 ..."
.\.venv\Scripts\python.exe -m uvicorn worklet.api.app:app --app-dir backend --reload-dir backend --host 127.0.0.1 --port 8000 --reload
