<#
.SYNOPSIS
  Reliable single-command local launcher for WARDIQ Studio on Windows PowerShell.
.DESCRIPTION
  1. Resolves the enclosing WARDIQ repository checkout and puts `<repo>/src` first on PYTHONPATH.
  2. Checks Python, Node.js, backend packages, and frontend node_modules.
  3. Checks whether ports 8000 (backend) or 5173 (frontend) are already occupied.
  4. Runs pending SQLite migrations (`python -m app.cli migrate`).
  5. Starts FastAPI (127.0.0.1:8000) and waits for `/api/health` before starting Vite (127.0.0.1:5173).
  6. On exit / Ctrl+C, shuts down ONLY the child processes started by this launcher.
#>

param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = "Stop"

$StudioRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $StudioRoot
$RepoSrc = Join-Path $RepoRoot "src"
$BackendDir = Join-Path $StudioRoot "backend"
$FrontendDir = Join-Path $StudioRoot "frontend"

# Ensure this checkout's WARDIQ modules take precedence over any editable install elsewhere
if (Test-Path $RepoSrc) {
    if ($env:PYTHONPATH) {
        $env:PYTHONPATH = "$RepoSrc;$($env:PYTHONPATH)"
    }
    else {
        $env:PYTHONPATH = $RepoSrc
    }
}

function Test-PortOccupied([int]$Port) {
    $listener = $null
    try {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
        $listener.Start()
        return $false
    }
    catch {
        return $true
    }
    finally {
        if ($listener) { $listener.Stop() }
    }
}

function Stop-ProcessTree([int]$ProcessId) {
    try {
        $children = Get-CimInstance Win32_Process -Filter "ParentProcessId=$ProcessId" -ErrorAction SilentlyContinue
        foreach ($child in $children) {
            Stop-ProcessTree -ProcessId $child.ProcessId
        }
        Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue
    }
    catch {
        # Process already exited
    }
}

# 1. Dependency checks
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python was not found on PATH. Install Python 3.12+ or add it to PATH."
    exit 1
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    if (Test-Path "C:\Program Files\nodejs\node.exe") {
        $env:PATH = "C:\Program Files\nodejs;" + $env:PATH
    }
    else {
        Write-Error "Node.js was not found. Install Node.js LTS before launching WARDIQ Studio."
        exit 1
    }
}

Write-Host "[1/4] Checking Python & frontend dependencies..." -ForegroundColor Cyan
python -c "import fastapi, uvicorn, argon2, PIL, wardiq, torch, transformers, jsonschema; from wardiq.personalization import context, rerank, wus_integration" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "Missing backend dependencies. Run from repo root: python -m pip install -e `".[data,color,ml]`" ; python -m pip install -r studio/backend/requirements.txt"
    exit 1
}

if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Error "Frontend dependencies not installed. Run: Set-Location `"$FrontendDir`"; npm.cmd ci"
    exit 1
}

# 2. Port occupancy checks
Write-Host "[2/4] Checking local ports ($BackendPort, $FrontendPort)..." -ForegroundColor Cyan
if (Test-PortOccupied -Port $BackendPort) {
    Write-Error "Cannot start WARDIQ Studio Backend: port $BackendPort on 127.0.0.1 is already in use. Stop the process using port $BackendPort or pass -BackendPort."
    exit 1
}
if (Test-PortOccupied -Port $FrontendPort) {
    Write-Error "Cannot start WARDIQ Studio Frontend: port $FrontendPort on 127.0.0.1 is already in use. Stop the process using port $FrontendPort or pass -FrontendPort."
    exit 1
}

# 3. Apply pending migrations
Write-Host "[3/4] Applying pending SQLite schema migrations..." -ForegroundColor Cyan
Push-Location $BackendDir
try {
    python -m app.cli migrate
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Database migration failed. Aborting launch."
        exit 1
    }
}
finally {
    Pop-Location
}

# 4. Launch backend + wait for /api/health, then launch frontend
$startedPids = @()
$backendProc = $null
$frontendProc = $null

try {
    Write-Host "[4/4] Starting FastAPI backend on http://127.0.0.1:$BackendPort ..." -ForegroundColor Green
    $backendProc = Start-Process -FilePath "python" `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort") `
        -WorkingDirectory $BackendDir `
        -NoNewWindow `
        -PassThru
    $startedPids += $backendProc.Id

    $healthUrl = "http://127.0.0.1:$BackendPort/api/health"
    $ready = $false
    for ($i = 0; $i -lt 40; $i++) {
        if ($backendProc.HasExited) {
            throw "WARDIQ Studio Backend exited unexpectedly (exit code $($backendProc.ExitCode))."
        }
        try {
            $resp = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2
            if ($resp.status -eq "ok") {
                $ready = $true
                break
            }
        }
        catch {
            Start-Sleep -Milliseconds 350
        }
    }

    if (-not $ready) {
        throw "Backend did not respond healthy at $healthUrl within the startup timeout."
    }

    Write-Host "Backend healthy at $healthUrl (schema v$($resp.schema_version), storage=$($resp.storage_backend))." -ForegroundColor Green
    Write-Host "Starting Vite frontend on http://127.0.0.1:$FrontendPort ..." -ForegroundColor Green

    $frontendProc = Start-Process -FilePath "npm.cmd" `
        -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "$FrontendPort") `
        -WorkingDirectory $FrontendDir `
        -NoNewWindow `
        -PassThru
    $startedPids += $frontendProc.Id

    Write-Host ""
    Write-Host "WARDIQ Studio is READY:" -ForegroundColor Green
    Write-Host "  Frontend: http://127.0.0.1:$FrontendPort" -ForegroundColor White
    Write-Host "  Backend:  http://127.0.0.1:$BackendPort" -ForegroundColor White
    Write-Host "Press Ctrl+C to stop both services started by this launcher." -ForegroundColor Yellow

    while (-not $backendProc.HasExited -and -not $frontendProc.HasExited) {
        Start-Sleep -Milliseconds 500
    }

    if ($backendProc.HasExited) {
        Write-Warning "Backend process exited (code $($backendProc.ExitCode)). Stopping launcher..."
    }
    if ($frontendProc.HasExited) {
        Write-Warning "Frontend process exited (code $($frontendProc.ExitCode)). Stopping launcher..."
    }
}
finally {
    Write-Host "Stopping WARDIQ Studio processes started by this launcher..." -ForegroundColor Yellow
    foreach ($pidToStop in $startedPids) {
        Stop-ProcessTree -ProcessId $pidToStop
    }
}
