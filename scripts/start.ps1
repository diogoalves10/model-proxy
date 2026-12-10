param(
    [switch]$DebugLogs
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

. "$PSScriptRoot\_env.ps1"
Import-DotEnv -Path (Join-Path $root '.env')

# Validar segredos
if ([string]::IsNullOrWhiteSpace($env:OPENCODE_API_KEY)) {
    Write-Host "OPENCODE_API_KEY está vazia no .env." -ForegroundColor Red
    exit 1
}
if ([string]::IsNullOrWhiteSpace($env:LITELLM_MASTER_KEY)) {
    Write-Host "LITELLM_MASTER_KEY está vazia no .env." -ForegroundColor Red
    exit 1
}
if (-not $env:LITELLM_MASTER_KEY.StartsWith('sk-')) {
    Write-Host "LITELLM_MASTER_KEY tem de começar por 'sk-'." -ForegroundColor Red
    exit 1
}

# Criar venv se não existir
$venv = Join-Path $root '.venv'
$litellm = Join-Path $venv 'Scripts\litellm.exe'
if (-not (Test-Path -LiteralPath $venv)) {
    Write-Host "A criar ambiente virtual em $venv ..." -ForegroundColor Cyan
    Push-Location $root
    # O pip escreve avisos no stderr (ex.: "[notice] A new release of pip").
    # Com o stderr redirecionado e 'Stop', o PS 5.1 parava aqui: conta só o exit code.
    $ErrorActionPreference = 'Continue'
    try {
        & python -m venv .venv
        if ($LASTEXITCODE -ne 0) { Write-Host "Falha ao criar a venv." -ForegroundColor Red; exit 1 }
        & (Join-Path $venv 'Scripts\python.exe') -m pip install -r requirements.txt
        if ($LASTEXITCODE -ne 0) { Write-Host "Falha ao instalar requirements.txt." -ForegroundColor Red; exit 1 }
    }
    finally {
        Pop-Location
        $ErrorActionPreference = 'Stop'
    }
}

if (-not (Test-Path -LiteralPath $litellm)) {
    Write-Host "litellm.exe não encontrado em $litellm. Verifica requirements.txt." -ForegroundColor Red
    exit 1
}

# Evitar problemas de codificação no Windows
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'

# Regenerar config.yaml a partir de profiles.yaml (perfil "auto" muda sozinho na data limite)
& (Join-Path $venv 'Scripts\python.exe') (Join-Path $PSScriptRoot 'build_config.py')
if ($LASTEXITCODE -ne 0) { Write-Host "Falha ao gerar config.yaml." -ForegroundColor Red; exit 1 }

$litellmArgs = @(
    '--config', (Join-Path $root 'config.yaml'),
    '--host', '127.0.0.1',
    '--port', '4000'
)
if ($DebugLogs) { $litellmArgs += '--detailed_debug' }

Write-Host "A iniciar proxy LiteLLM em http://127.0.0.1:4000 ..." -ForegroundColor Green
# O uvicorn escreve os logs INFO no stderr. Com o stderr redirecionado (*> no
# autostart), o PowerShell 5.1 transforma cada linha num erro, e com 'Stop'
# o script parava logo na primeira. A partir daqui conta só o exit code.
$ErrorActionPreference = 'Continue'
& $litellm @litellmArgs
exit $LASTEXITCODE
