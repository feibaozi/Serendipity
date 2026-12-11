param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$CheckOnly,
    [int]$BackendPort = 8703
)

$ErrorActionPreference = 'Stop'

$repoRoot = $PSScriptRoot
$backendDir = Join-Path $repoRoot 'v2/backend'
$frontendDir = Join-Path $repoRoot 'v2/frontend'
$envFile = Join-Path $repoRoot '.env'

$hostPython = 'C:\veighna_studio\python.exe'
if (-not (Test-Path -LiteralPath $hostPython)) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $cmd) {
        throw 'Host Python not found. Install Python or ensure C:\veighna_studio\python.exe is available.'
    }
    $hostPython = $cmd.Source
}

if (-not (Test-Path -LiteralPath $backendDir)) {
    throw "Backend directory missing: $backendDir"
}
if (-not (Test-Path -LiteralPath $frontendDir)) {
    throw "Frontend directory missing: $frontendDir"
}

$hasEnv = Test-Path -LiteralPath $envFile
Write-Host "[Serendipity V2] Python  : $hostPython"
Write-Host "[Serendipity V2] .env    : $(if ($hasEnv) { 'found (will pass --env-file ../../.env)' } else { 'missing (using process env)' })"
Write-Host "[Serendipity V2] Backend : http://127.0.0.1:$BackendPort/api/v2/health"
Write-Host "[Serendipity V2] Frontend: http://127.0.0.1:5173"

if ($CheckOnly) {
    exit 0
}

$uvicornArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$BackendPort")
if ($hasEnv) {
    $uvicornArgs += @('--env-file', '../../.env')
}

if ($BackendOnly) {
    Push-Location $backendDir
    try {
        & $hostPython @uvicornArgs
        exit $LASTEXITCODE
    } finally {
        Pop-Location
    }
}

if ($FrontendOnly) {
    Push-Location $frontendDir
    try {
        npm run dev
        exit $LASTEXITCODE
    } finally {
        Pop-Location
    }
}

# Start backend and frontend in separate terminal windows
$backendCmd = "Set-Location '$backendDir'; & '$hostPython' $($uvicornArgs -join ' ')"
$frontendCmd = "Set-Location '$frontendDir'; npm run dev"

Start-Process powershell -ArgumentList @('-NoExit', '-Command', $backendCmd) | Out-Null
Start-Process powershell -ArgumentList @('-NoExit', '-Command', $frontendCmd) | Out-Null
Write-Host "[Serendipity V2] Launched backend ($BackendPort) and frontend (5173) windows."
