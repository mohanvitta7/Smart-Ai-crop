# SmartCrop AI — One-Click Local Demonstration Launcher
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$Uvicorn = Join-Path $BackendDir ".venv\Scripts\uvicorn.exe"

if (-not (Test-Path $Uvicorn)) {
    Write-Error "Backend virtual environment not found at $Uvicorn"
    exit 1
}

Write-Host "Starting SmartCrop AI Backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process -FilePath $Uvicorn -ArgumentList "app.main:app", "--host", "127.0.0.1", "--port", "8000" -WorkingDirectory $BackendDir

Write-Host "Starting SmartCrop AI Frontend on http://127.0.0.1:4173 ..." -ForegroundColor Green
Start-Process -FilePath "cmd.exe" -ArgumentList "/k", "npx vite preview --host 127.0.0.1 --port 4173" -WorkingDirectory $FrontendDir

# Wait for backend health check
for ($i = 0; $i -lt 20; $i++) {
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v2/health" -TimeoutSec 2
        if ($resp.status -eq "ok") { break }
    } catch {
        Start-Sleep -Seconds 1
    }
}

Write-Host "SmartCrop AI is ready at http://127.0.0.1:4173/" -ForegroundColor Cyan
Start-Process "http://127.0.0.1:4173/"
