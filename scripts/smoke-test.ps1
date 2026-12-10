# Smoke test of the local LiteLLM gateway (http://127.0.0.1:4000).
# Uso: .\scripts\smoke-test.ps1 [-Upstream]
# Exit code = number of failures.
param(
    [switch]$Upstream
)

$ErrorActionPreference = 'Stop'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

$root = Join-Path $PSScriptRoot '..'
$envFile = Join-Path $root '.env'
$base = 'http://127.0.0.1:4000'
$timeout = 60

# Loads .env (KEY=VALUE, '#' = comment) into a local hashtable
$cfg = @{}
if (Test-Path $envFile) {
    foreach ($line in (Get-Content -LiteralPath $envFile -Encoding UTF8)) {
        $l = $line.Trim()
        if ($l -eq '' -or $l.StartsWith('#')) { continue }
        $i = $l.IndexOf('=')
        if ($i -lt 1) { continue }
        $k = $l.Substring(0, $i).Trim()
        $v = $l.Substring($i + 1).Trim()
        if ($v.Length -ge 2 -and (($v.StartsWith('"') -and $v.EndsWith('"')) -or ($v.StartsWith("'") -and $v.EndsWith("'")))) {
            $v = $v.Substring(1, $v.Length - 2)
        }
        $cfg[$k] = $v
    }
} else {
    Write-Host "[WARNING] .env file not found: $envFile"
}
$master = $cfg['LITELLM_MASTER_KEY']
$ocKey = $cfg['OPENCODE_API_KEY']

# Plain test prompts (no accents needed)

$msgOk = "Reply: ok"
$msgHora = "What time is it? Use the tool."

$script:failures = 0
function Ok([string]$m) { Write-Host "[OK] $m" }
function Fail([string]$m) { Write-Host "[FAIL] $m"; $script:failures++ }

function Get-Error($e) {
    $m = $e.Exception.Message
    try {
        if ($e.Exception.Response) {
            $m = "HTTP " + [int]$e.Exception.Response.StatusCode + " - " + $m
        }
    } catch { }
    return $m
}

function ConvertTo-Bytes($obj) {
    $json = $obj | ConvertTo-Json -Depth 10 -Compress
    # Unary comma: stops PowerShell unrolling the byte[] into object[]
    return ,[Text.Encoding]::UTF8.GetBytes($json)
    # Note: models reason before the text; a low max_tokens leaves the text empty.
}

function Get-AuthHeaders($key) {
    return @{ 'Authorization' = "Bearer $key" }
}

function Get-AnthropicHeaders($key) {
    return @{
        'Authorization'     = "Bearer $key"
        'anthropic-version' = '2023-06-01'
    }
}

# ---------- Test 0: upstream models (optional) ----------
if ($Upstream) {
    Write-Host '--- Test 0: OpenCode Go upstream model list ---'
    if (-not $ocKey) {
        Fail 'OPENCODE_API_KEY missing from .env'
    } else {
        $urls = @(
            'https://opencode.ai/inference/go/v1/models',
            'https://opencode.ai/zen/go/v1/models'
        )
        $worked = $false
        foreach ($u in $urls) {
            try {
                $r = Invoke-RestMethod -Uri $u -Method Get -Headers (Get-AuthHeaders $ocKey) -UseBasicParsing -TimeoutSec $timeout
                $ids = @()
                if ($r.data) { $ids = @($r.data | ForEach-Object { $_.id }) }
                Ok "Upstream answered at $u ($($ids.Count) models)"
                foreach ($id in $ids) { Write-Host "    $id" }
                $worked = $true
                break
            } catch {
                Write-Host "    $u failed: $(Get-Error $_)"
            }
        }
        if (-not $worked) { Fail 'No upstream endpoint answered' }
    }
}

if (-not $master) {
    Write-Host '[WARNING] LITELLM_MASTER_KEY missing from .env; authenticated tests will fail'
}

# ---------- Test 1: liveliness ----------
Write-Host '--- Test 1: /health/liveliness ---'
try {
    $r = Invoke-WebRequest -Uri "$base/health/liveliness" -Method Get -UseBasicParsing -TimeoutSec $timeout
    if ($r.StatusCode -eq 200) { Ok 'Proxy alive' } else { Fail "HTTP status $($r.StatusCode)" }
} catch {
    Fail "Proxy unreachable: $(Get-Error $_)"
}

# ---------- Test 2: models ----------
Write-Host '--- Test 2: /v1/models ---'
try {
    $r = Invoke-RestMethod -Uri "$base/v1/models" -Method Get -Headers (Get-AuthHeaders $master) -UseBasicParsing -TimeoutSec $timeout
    $ids = @($r.data | ForEach-Object { $_.id })
    $em = @()
    foreach ($m in @('planner', 'executor', 'fast')) { if ($ids -notcontains $m) { $em += $m } }
    if ($em.Count -eq 0) { Ok 'planner, executor and fast listed' }
    else { Fail ("Missing aliases: " + ($em -join ', ') + " (found: " + ($ids -join ', ') + ")") }
} catch {
    Fail "Error listing models: $(Get-Error $_)"
}

# ---------- Test 3: chat/completions ----------
Write-Host '--- Test 3: /v1/chat/completions (executor) ---'
try {
    $body = @{
        model      = 'executor'
        max_tokens = 400
        messages   = @(@{ role = 'user'; content = $msgOk })
    }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-RestMethod -Uri "$base/v1/chat/completions" -Method Post -Headers (Get-AuthHeaders $master) `
        -ContentType 'application/json; charset=utf-8' -Body (ConvertTo-Bytes $body) -UseBasicParsing -TimeoutSec $timeout
    $sw.Stop()
    $txt = $r.choices[0].message.content
    if ($txt) { Ok "Reply: '$txt' ($($sw.ElapsedMilliseconds) ms)" }
    else { Fail "No text in reply ($($sw.ElapsedMilliseconds) ms)" }
} catch {
    Fail "Error in chat/completions: $(Get-Error $_)"
}

# ---------- Test 4: /v1/messages (Anthropic) ----------
Write-Host '--- Test 4: /v1/messages (planner) ---'
try {
    $body = @{
        model      = 'planner'
        max_tokens = 400
        messages   = @(@{ role = 'user'; content = $msgOk })
    }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-RestMethod -Uri "$base/v1/messages" -Method Post -Headers (Get-AnthropicHeaders $master) `
        -ContentType 'application/json; charset=utf-8' -Body (ConvertTo-Bytes $body) -UseBasicParsing -TimeoutSec $timeout
    $sw.Stop()
    $txt = (@($r.content | Where-Object { $_.type -eq 'text' } | ForEach-Object { $_.text }) -join '')
    if ($txt) { Ok "Reply: '$txt' ($($sw.ElapsedMilliseconds) ms)" }
    else { Fail "No text block in reply ($($sw.ElapsedMilliseconds) ms)" }
} catch {
    Fail "Error in /v1/messages: $(Get-Error $_)"
}

# ---------- Test 5: tool_use ----------
Write-Host '--- Test 5: /v1/messages with tool (executor) ---'
try {
    $body = @{
        model      = 'executor'
        max_tokens = 200
        tools      = @(@{
                name         = 'get_time'
                description  = 'Returns the current time.'
                input_schema = @{ type = 'object'; properties = @{} }
            })
        messages   = @(@{ role = 'user'; content = $msgHora })
    }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-RestMethod -Uri "$base/v1/messages" -Method Post -Headers (Get-AnthropicHeaders $master) `
        -ContentType 'application/json; charset=utf-8' -Body (ConvertTo-Bytes $body) -UseBasicParsing -TimeoutSec $timeout
    $sw.Stop()
    $tu = @($r.content | Where-Object { $_.type -eq 'tool_use' })
    if ($tu.Count -gt 0 -and $r.stop_reason -eq 'tool_use') {
        Ok "tool_use received: $($tu[0].name) ($($sw.ElapsedMilliseconds) ms)"
    } else {
        Fail "No tool_use (tool_use blocks: $($tu.Count); stop_reason=$($r.stop_reason))"
    }
} catch {
    Fail "Error in tool test: $(Get-Error $_)"
}

# ---------- Test 6: streaming ----------
Write-Host '--- Test 6: /v1/messages with stream ---'
try {
    $body = @{
        model      = 'planner'
        max_tokens = 400
        stream     = $true
        messages   = @(@{ role = 'user'; content = $msgOk })
    }
    $r = Invoke-WebRequest -Uri "$base/v1/messages" -Method Post -Headers (Get-AnthropicHeaders $master) `
        -ContentType 'application/json; charset=utf-8' -Body (ConvertTo-Bytes $body) -UseBasicParsing -TimeoutSec $timeout
    $raw = $r.Content
    if ($raw -is [byte[]]) { $raw = [Text.Encoding]::UTF8.GetString($raw) }
    $raw = [string]$raw
    $hasStart = $raw.Contains('event: message_start')
    $hasStop = $raw.Contains('event: message_stop')
    if ($hasStart -and $hasStop) { Ok 'message_start and message_stop events present' }
    else { Fail "Missing events (message_start=$hasStart, message_stop=$hasStop)" }
} catch {
    Fail "Error in streaming: $(Get-Error $_)"
}

# ---------- Summary ----------
Write-Host ''
if ($script:failures -eq 0) { Write-Host 'Summary: all tests passed.' }
else { Write-Host "Summary: $($script:failures) failure(s)." }
exit $script:failures
