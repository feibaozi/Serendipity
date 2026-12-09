param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$researchPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $researchPython)) {
    throw 'Research environment missing. Create project .venv and install v2/backend/requirements-research.txt (see v2/README.md).'
}
Push-Location (Join-Path $PSScriptRoot 'v2/backend')
try {
    & $researchPython -m app.research_lab.runtime
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if (-not $CheckOnly) {
        & $researchPython -m uvicorn app.main:app --host 127.0.0.1 --port 8704
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
