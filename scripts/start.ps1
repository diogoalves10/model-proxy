param(
    [switch]$DebugLogs
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

. "$PSScriptRoot\_env.ps1"
Import-DotEnv -Path (Join-Path $root '.env')

# Validate secrets
if ([string]::IsNullOrWhiteSpace($env:OPENCODE_API_KEY)) {
    Write-Host "OPENCODE_API_KEY is empty in .env." -ForegroundColor Red
    exit 1
}
if ([string]::IsNullOrWhiteSpace($env:LITELLM_MASTER_KEY)) {
    Write-Host "LITELLM_MASTER_KEY is empty in .env." -ForegroundColor Red
    exit 1
}
if (-not $env:LITELLM_MASTER_KEY.StartsWith('sk-')) {
    Write-Host "LITELLM_MASTER_KEY must start with 'sk-'." -ForegroundColor Red
    exit 1
}

# Create venv if missing
$venv = Join-Path $root '.venv'
$litellm = Join-Path $venv 'Scripts\litellm.exe'
if (-not (Test-Path -LiteralPath $venv)) {
    Write-Host "Creating virtual environment at $venv ..." -ForegroundColor Cyan
    Push-Location $root
    # pip writes warnings to stderr (e.g. "[notice] A new release of pip").
    # With stderr redirected and 'Stop', PS 5.1 stopped here: only the exit code counts.
    $ErrorActionPreference = 'Continue'
    try {
        & python -m venv .venv
        if ($LASTEXITCODE -ne 0) { Write-Host "Failed to create the venv." -ForegroundColor Red; exit 1 }
        & (Join-Path $venv 'Scripts\python.exe') -m pip install -r requirements.txt
        if ($LASTEXITCODE -ne 0) { Write-Host "Failed to install requirements.txt." -ForegroundColor Red; exit 1 }
    }
    finally {
        Pop-Location
        $ErrorActionPreference = 'Stop'
    }
}

if (-not (Test-Path -LiteralPath $litellm)) {
    Write-Host "litellm.exe not found at $litellm. Check requirements.txt." -ForegroundColor Red
    exit 1
}

# Avoid encoding problems on Windows
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'

# Regenerate config.yaml from profiles.yaml (the "auto" profile switches itself at the cutoff date)
& (Join-Path $venv 'Scripts\python.exe') (Join-Path $PSScriptRoot 'build_config.py')
if ($LASTEXITCODE -ne 0) { Write-Host "Failed to generate config.yaml." -ForegroundColor Red; exit 1 }

$litellmArgs = @(
    '--config', (Join-Path $root 'config.yaml'),
    '--host', '127.0.0.1',
    '--port', '4000'
)
if ($DebugLogs) { $litellmArgs += '--detailed_debug' }

Write-Host "Starting LiteLLM proxy at http://127.0.0.1:4000 ..." -ForegroundColor Green
# uvicorn writes INFO logs to stderr. With stderr redirected (*> in
# autostart), PowerShell 5.1 turns each line into an error, and with 'Stop'
# the script stopped at the first one. From here only the exit code counts.
$ErrorActionPreference = 'Continue'
& $litellm @litellmArgs
exit $LASTEXITCODE
