# Smoke test do gateway LiteLLM local (http://127.0.0.1:4000).
# Uso: .\scripts\smoke-test.ps1 [-Upstream]
# Codigo de saida = numero de falhas.
param(
    [switch]$Upstream
)

$ErrorActionPreference = 'Stop'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

$root = Join-Path $PSScriptRoot '..'
$envFile = Join-Path $root '.env'
$base = 'http://127.0.0.1:4000'
$timeout = 60

# Carrega .env (KEY=VALUE, '#' = comentario) para um hashtable local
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
    Write-Host "[AVISO] Ficheiro .env nao encontrado: $envFile"
}
$master = $cfg['LITELLM_MASTER_KEY']
$ocKey = $cfg['OPENCODE_API_KEY']

# Textos com acentos construidos por codigo (evita problemas de encoding do ficheiro)
$o = [string][char]0xF3   # o com acento agudo
$a = [string][char]0xE3   # a com til
$msgOk = "Responde s$($o): ok"
$msgHora = "Que horas s$($a)o? Usa a tool."

$script:falhas = 0
function Ok([string]$m) { Write-Host "[OK] $m" }
function Falha([string]$m) { Write-Host "[FALHA] $m"; $script:falhas++ }

function Get-Erro($e) {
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
    # Vírgula unária: impede o PowerShell de desenrolar o byte[] em object[]
    return ,[Text.Encoding]::UTF8.GetBytes($json)
    # Nota: os modelos fazem reasoning antes do texto; max_tokens baixo deixa o texto vazio.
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

# ---------- Teste 0: modelos upstream (opcional) ----------
if ($Upstream) {
    Write-Host '--- Teste 0: lista de modelos upstream OpenCode Go ---'
    if (-not $ocKey) {
        Falha 'OPENCODE_API_KEY em falta no .env'
    } else {
        $urls = @(
            'https://opencode.ai/inference/go/v1/models',
            'https://opencode.ai/zen/go/v1/models'
        )
        $funcionou = $false
        foreach ($u in $urls) {
            try {
                $r = Invoke-RestMethod -Uri $u -Method Get -Headers (Get-AuthHeaders $ocKey) -UseBasicParsing -TimeoutSec $timeout
                $ids = @()
                if ($r.data) { $ids = @($r.data | ForEach-Object { $_.id }) }
                Ok "Upstream respondeu em $u ($($ids.Count) modelos)"
                foreach ($id in $ids) { Write-Host "    $id" }
                $funcionou = $true
                break
            } catch {
                Write-Host "    $u falhou: $(Get-Erro $_)"
            }
        }
        if (-not $funcionou) { Falha 'Nenhum endpoint upstream respondeu' }
    }
}

if (-not $master) {
    Write-Host '[AVISO] LITELLM_MASTER_KEY em falta no .env; testes autenticados vao falhar'
}

# ---------- Teste 1: liveliness ----------
Write-Host '--- Teste 1: /health/liveliness ---'
try {
    $r = Invoke-WebRequest -Uri "$base/health/liveliness" -Method Get -UseBasicParsing -TimeoutSec $timeout
    if ($r.StatusCode -eq 200) { Ok 'Proxy vivo' } else { Falha "Estado HTTP $($r.StatusCode)" }
} catch {
    Falha "Proxy inacessivel: $(Get-Erro $_)"
}

# ---------- Teste 2: modelos ----------
Write-Host '--- Teste 2: /v1/models ---'
try {
    $r = Invoke-RestMethod -Uri "$base/v1/models" -Method Get -Headers (Get-AuthHeaders $master) -UseBasicParsing -TimeoutSec $timeout
    $ids = @($r.data | ForEach-Object { $_.id })
    $em = @()
    foreach ($m in @('planner', 'executor', 'fast')) { if ($ids -notcontains $m) { $em += $m } }
    if ($em.Count -eq 0) { Ok 'planner, executor e fast listados' }
    else { Falha ("Aliases em falta: " + ($em -join ', ') + " (encontrados: " + ($ids -join ', ') + ")") }
} catch {
    Falha "Erro ao listar modelos: $(Get-Erro $_)"
}

# ---------- Teste 3: chat/completions ----------
Write-Host '--- Teste 3: /v1/chat/completions (executor) ---'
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
    if ($txt) { Ok "Resposta: '$txt' ($($sw.ElapsedMilliseconds) ms)" }
    else { Falha "Resposta sem texto ($($sw.ElapsedMilliseconds) ms)" }
} catch {
    Falha "Erro no chat/completions: $(Get-Erro $_)"
}

# ---------- Teste 4: /v1/messages (Anthropic) ----------
Write-Host '--- Teste 4: /v1/messages (planner) ---'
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
    if ($txt) { Ok "Resposta: '$txt' ($($sw.ElapsedMilliseconds) ms)" }
    else { Falha "Sem bloco de texto na resposta ($($sw.ElapsedMilliseconds) ms)" }
} catch {
    Falha "Erro no /v1/messages: $(Get-Erro $_)"
}

# ---------- Teste 5: tool_use ----------
Write-Host '--- Teste 5: /v1/messages com tool (executor) ---'
try {
    $body = @{
        model      = 'executor'
        max_tokens = 200
        tools      = @(@{
                name         = 'get_time'
                description  = 'Devolve a hora atual.'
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
        Ok "tool_use recebido: $($tu[0].name) ($($sw.ElapsedMilliseconds) ms)"
    } else {
        Falha "Sem tool_use (blocos tool_use: $($tu.Count); stop_reason=$($r.stop_reason))"
    }
} catch {
    Falha "Erro no teste de tool: $(Get-Erro $_)"
}

# ---------- Teste 6: streaming ----------
Write-Host '--- Teste 6: /v1/messages com stream ---'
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
    $temStart = $raw.Contains('event: message_start')
    $temStop = $raw.Contains('event: message_stop')
    if ($temStart -and $temStop) { Ok 'Eventos message_start e message_stop presentes' }
    else { Falha "Eventos em falta (message_start=$temStart, message_stop=$temStop)" }
} catch {
    Falha "Erro no streaming: $(Get-Erro $_)"
}

# ---------- Resumo ----------
Write-Host ''
if ($script:falhas -eq 0) { Write-Host 'Resumo: todos os testes passaram.' }
else { Write-Host "Resumo: $($script:falhas) falha(s)." }
exit $script:falhas
