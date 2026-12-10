#
# Lança o Claude Code através do proxy LiteLLM local.
# Todas as variáveis são definidas apenas no âmbito Process (nunca toca em
# ficheiros de definições do utilizador).
# NOTA: se ~/.claude/settings.json tiver um bloco "env", este sobrepõe-se
# às variáveis abaixo. Verifica com /status dentro do claude.
#

$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

. "$PSScriptRoot\_env.ps1"
Import-DotEnv -Path (Join-Path $root '.env')

if ([string]::IsNullOrWhiteSpace($env:LITELLM_MASTER_KEY)) {
    Write-Host "LITELLM_MASTER_KEY está vazia no .env." -ForegroundColor Red
    exit 1
}

# Verificar se o proxy responde
$proxyOk = $false
try {
    $r = Invoke-WebRequest -Uri 'http://127.0.0.1:4000/health/liveliness' -UseBasicParsing -TimeoutSec 3
    if ($r.StatusCode -eq 200) { $proxyOk = $true }
}
catch {
    $proxyOk = $false
}
if (-not $proxyOk) {
    Write-Host "Proxy não está a correr. Corre scripts\start.ps1 primeiro." -ForegroundColor Red
    exit 1
}

$env:ANTHROPIC_BASE_URL = 'http://127.0.0.1:4000'
$env:ANTHROPIC_AUTH_TOKEN = $env:LITELLM_MASTER_KEY
$env:ANTHROPIC_MODEL = 'planner'
$env:ANTHROPIC_DEFAULT_OPUS_MODEL = 'planner'
$env:ANTHROPIC_DEFAULT_SONNET_MODEL = 'executor'
# Subagents e tarefas de fundo no nível fast (perfil ember-sub: Muse Ember, com fallback Go)
$env:ANTHROPIC_DEFAULT_HAIKU_MODEL = 'fast'
$env:CLAUDE_CODE_SUBAGENT_MODEL = 'fast'
$env:CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = '1'
$env:CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS = '1'

# ANTHROPIC_API_KEY conflita com AUTH_TOKEN; a chave upstream não é precisa no claude
Remove-Item Env:\ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
Remove-Item Env:\OPENCODE_API_KEY -ErrorAction SilentlyContinue

& claude @args
exit $LASTEXITCODE
