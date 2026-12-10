#
# Launches Claude Code through the local LiteLLM proxy.
# All variables are set in Process scope only (never touches
# the user's settings files).
# NOTE: if ~/.claude/settings.json has an "env" block, it overrides
# the variables below. Check with /status inside claude.
#

$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

. "$PSScriptRoot\_env.ps1"
Import-DotEnv -Path (Join-Path $root '.env')

if ([string]::IsNullOrWhiteSpace($env:LITELLM_MASTER_KEY)) {
    Write-Host "LITELLM_MASTER_KEY is empty in .env." -ForegroundColor Red
    exit 1
}

# Check whether the proxy responds
$proxyOk = $false
try {
    $r = Invoke-WebRequest -Uri 'http://127.0.0.1:4000/health/liveliness' -UseBasicParsing -TimeoutSec 3
    if ($r.StatusCode -eq 200) { $proxyOk = $true }
}
catch {
    $proxyOk = $false
}
if (-not $proxyOk) {
    Write-Host "Proxy is not running. Run scripts\start.ps1 first." -ForegroundColor Red
    exit 1
}

$env:ANTHROPIC_BASE_URL = 'http://127.0.0.1:4000'
$env:ANTHROPIC_AUTH_TOKEN = $env:LITELLM_MASTER_KEY
$env:ANTHROPIC_MODEL = 'planner'
$env:ANTHROPIC_DEFAULT_OPUS_MODEL = 'planner'
$env:ANTHROPIC_DEFAULT_SONNET_MODEL = 'executor'
# Subagents and background tasks on the fast tier (ember-sub profile: Muse Ember, Go fallback)
$env:ANTHROPIC_DEFAULT_HAIKU_MODEL = 'fast'
$env:CLAUDE_CODE_SUBAGENT_MODEL = 'fast'
$env:CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = '1'
$env:CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS = '1'

# ANTHROPIC_API_KEY conflicts with AUTH_TOKEN; the upstream key is not needed in claude
Remove-Item Env:\ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
Remove-Item Env:\OPENCODE_API_KEY -ErrorAction SilentlyContinue

& claude @args
exit $LASTEXITCODE
