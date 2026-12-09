# AgentHub One-Command Development Startup (Windows PowerShell)
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RootDir

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example. Remember to add your GEMINI_API_KEY or GROQ_API_KEY." -ForegroundColor Yellow
}

# 1. Backend virtual environment & dependencies
$VenvPython = Join-Path $RootDir "backend\venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating Python virtual environment..." -ForegroundColor Cyan
    python -m venv (Join-Path $RootDir "backend\venv")
}

Write-Host "Installing backend dependencies..." -ForegroundColor Cyan
& $VenvPython -m pip install -q -r (Join-Path $RootDir "backend\requirements.txt")

Write-Host "Initializing SQLite database..." -ForegroundColor Cyan
& $VenvPython (Join-Path $RootDir "backend\scripts\init_db.py")

# 2. Frontend dependencies
$NodeModules = Join-Path $RootDir "frontend\node_modules"
if (-not (Test-Path $NodeModules)) {
    Write-Host "Installing frontend dependencies..." -ForegroundColor Cyan
    Push-Location (Join-Path $RootDir "frontend")
    npm install
    Pop-Location
}

# 3. Start Backend and Frontend
Write-Host "Starting AgentHub Backend (http://localhost:8000) and Frontend (http://localhost:5173)..." -ForegroundColor Green
$BackendProc = Start-Process -FilePath $VenvPython -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload" -WorkingDirectory (Join-Path $RootDir "backend") -PassThru

try {
    Push-Location (Join-Path $RootDir "frontend")
    npm run dev
} finally {
    Pop-Location
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
}
