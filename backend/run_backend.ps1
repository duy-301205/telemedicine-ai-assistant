[CmdletBinding()]
param(
    [switch]$CheckOnly
)

$ErrorActionPreference = 'Stop'
$BackendRoot = $PSScriptRoot
Push-Location $BackendRoot
try {
    $Python = Join-Path $BackendRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $Python)) {
        throw 'Locked backend environment is missing. Run uv sync --locked first.'
    }

    # load_app_config validates DATABASE_URL and auth keys/budgets before serving.
    if ($CheckOnly) {
        & $Python -c 'from app.main import load_app_config; load_app_config()'
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } else {
        & $Python -m app.main
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
} finally {
    Pop-Location
}
