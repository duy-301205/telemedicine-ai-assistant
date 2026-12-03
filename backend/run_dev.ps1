[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$BackendRoot = $PSScriptRoot
$RepoRoot = Split-Path -Parent $BackendRoot
$DevEnv = Join-Path $RepoRoot '.env.local'
$ComposeFile = Join-Path $RepoRoot 'compose.yaml'

function New-HexSecret([int]$ByteCount) {
    $bytes = New-Object byte[] $ByteCount
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $generator.GetBytes($bytes)
    } finally {
        $generator.Dispose()
    }
    [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Docker is required. Install/start Docker Desktop first.'
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'uv is required. Install uv first.'
}

if (-not (Test-Path -LiteralPath $DevEnv)) {
    $dbPassword = New-HexSecret 24
    $jwtKey = New-HexSecret 32
    $rateKey = New-HexSecret 32
    $adminPassword = 'Dev!a9' + (New-HexSecret 24)
    $adminEmail = Read-Host 'Email for the local ADMIN account'
    if ([string]::IsNullOrWhiteSpace($adminEmail)) {
        throw 'A local ADMIN email is required.'
    }
    $lines = @(
        'POSTGRES_DB=telemedicine_dev',
        'POSTGRES_USER=telemedicine_dev',
        "POSTGRES_PASSWORD=$dbPassword",
        "DATABASE_URL=postgresql+psycopg://telemedicine_dev:${dbPassword}@127.0.0.1:15432/telemedicine_dev",
        "AUTH_JWT_KEY_HEX=$jwtKey",
        "AUTH_RATE_HMAC_KEY_HEX=$rateKey",
        'AUTH_JWT_ISSUER=telemedicine-local',
        'AUTH_JWT_AUDIENCE=telemedicine-local',
        'AUTH_ORIGIN=http://127.0.0.1:5173',
        'AUTH_ALLOW_HTTP_LOOPBACK=1',
        'AUTH_WORKERS=1',
        'AUTH_LOGIN_SLOTS=8',
        'AUTH_VERIFIER_SLOTS=4',
        "DEV_ADMIN_EMAIL=$adminEmail",
        "DEV_ADMIN_PASSWORD=$adminPassword"
    )
    [IO.File]::WriteAllLines($DevEnv, $lines, [Text.UTF8Encoding]::new($false))
    Write-Output 'Created ignored .env.local with local-only secrets and a one-time ADMIN password.'
}

Push-Location $RepoRoot
try {
    & docker compose --project-directory $RepoRoot --env-file $DevEnv -f $ComposeFile up -d --wait db
    if ($LASTEXITCODE -ne 0) { throw 'Could not start PostgreSQL. Check Docker Desktop.' }
} finally {
    Pop-Location
}

Push-Location $BackendRoot
try {
    & uv sync --locked
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependency setup failed.' }

    & uv run --locked --env-file ../.env.local alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }

    & uv run --locked --env-file ../.env.local python dev_bootstrap.py
    if ($LASTEXITCODE -ne 0) { throw 'Local ADMIN bootstrap failed.' }

    Write-Output 'Starting Backend at http://127.0.0.1:8000 (Ctrl+C to stop).'
    & uv run --locked --env-file ../.env.local python -m app.main
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
