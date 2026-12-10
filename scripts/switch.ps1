# Troca o perfil de modelos do proxy, regenera config.yaml e reinicia o proxy.
#   .\scripts\switch.ps1 ember-sub -> Muse Ember só em fast/trivial (subagents), resto no Go
#   .\scripts\switch.ps1 ember   -> Muse Ember por defeito, Go como fallback
#   .\scripts\switch.ps1 go      -> só OpenCode Go
#   .\scripts\switch.ps1 auto    -> ember-sub até 2026-12-15, depois go
#   .\scripts\switch.ps1         -> regenera com o perfil atual (depois de editar profiles.yaml)
#   .\scripts\switch.ps1 -Show   -> só mostra o perfil ativo
param(
    [ValidateSet('ember-sub', 'ember', 'go', 'auto', '')]
    [string]$Profile = '',
    [switch]$Show,
    [switch]$NoRestart
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$py = Join-Path $root '.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'

if ($Show) { & $py (Join-Path $PSScriptRoot 'build_config.py') --show; exit $LASTEXITCODE }

if ($Profile) { Set-Content -Path (Join-Path $root '.profile') -Value $Profile -Encoding ascii -NoNewline }

& $py (Join-Path $PSScriptRoot 'build_config.py')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ($NoRestart) { exit 0 }

# Reinicia o proxy na porta 4000, se estiver a correr (só se for um processo do LiteLLM)
$listener = Get-NetTCPConnection -LocalPort 4000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) {
    # No Windows o python da venv delega no interpretador base: identificar pela linha de comando
    $p = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)" -ErrorAction SilentlyContinue
    if ($p -and $p.CommandLine -match 'litellm' -and $p.CommandLine -like "*$root*") {
        Write-Host "A parar o proxy (PID $($p.ProcessId))..." -ForegroundColor Yellow
        Stop-Process -Id $p.ProcessId -Force
        Start-Sleep -Milliseconds 800
    } elseif ($p) {
        Write-Host "A porta 4000 está ocupada por outro programa ($($p.Name)). Não reiniciei." -ForegroundColor Red
        exit 1
    }
}

# Arranque escondido: litellm.exe direto, com as variáveis do .env neste processo
. "$PSScriptRoot\_env.ps1"
Import-DotEnv -Path (Join-Path $root '.env')
$env:PYTHONIOENCODING = 'utf-8'
New-Item -ItemType Directory -Force (Join-Path $root 'logs') | Out-Null
Start-Process -FilePath (Join-Path $root '.venv\Scripts\litellm.exe') -WorkingDirectory $root -WindowStyle Hidden `
    -ArgumentList @('--config', "`"$root\config.yaml`"", '--host', '127.0.0.1', '--port', '4000') `
    -RedirectStandardOutput (Join-Path $root 'logs\proxy.log') -RedirectStandardError (Join-Path $root 'logs\proxy.err.log') | Out-Null

for ($i = 0; $i -lt 120; $i++) {
    try {
        if ((Invoke-WebRequest http://127.0.0.1:4000/health/liveliness -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) {
            Write-Host "Proxy a correr em http://127.0.0.1:4000 (log: logs\proxy.log)" -ForegroundColor Green
            exit 0
        }
    } catch { }
    Start-Sleep -Milliseconds 750
}
Write-Host "O proxy não respondeu em 90 s. Vê logs\proxy.log e logs\proxy.err.log." -ForegroundColor Red
exit 1
