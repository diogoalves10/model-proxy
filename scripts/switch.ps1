# Switches the proxy model profile, regenerates config.yaml and restarts the proxy.
#   .\scripts\switch.ps1 ember-sub -> Muse Ember only on fast/trivial (subagents), rest on Go
#   .\scripts\switch.ps1 ember   -> Muse Ember by default, Go as fallback
#   .\scripts\switch.ps1 go      -> OpenCode Go only
#   .\scripts\switch.ps1 auto    -> ember-sub until 2026-12-15, then go
#   .\scripts\switch.ps1         -> regenerates with the current profile (after editing profiles.yaml)
#   .\scripts\switch.ps1 -Show   -> only shows the active profile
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

# Restarts the proxy on port 4000, if running (only if it is a LiteLLM process)
$listener = Get-NetTCPConnection -LocalPort 4000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) {
    # On Windows the venv python delegates to the base interpreter: identify by command line
    $p = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)" -ErrorAction SilentlyContinue
    if ($p -and $p.CommandLine -match 'litellm' -and $p.CommandLine -like "*$root*") {
        Write-Host "Stopping the proxy (PID $($p.ProcessId))..." -ForegroundColor Yellow
        Stop-Process -Id $p.ProcessId -Force
        Start-Sleep -Milliseconds 800
    } elseif ($p) {
        Write-Host "Port 4000 is busy with another program ($($p.Name)). Not restarted." -ForegroundColor Red
        exit 1
    }
}

# Hidden start: litellm.exe directly, with this process's .env variables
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
            Write-Host "Proxy running at http://127.0.0.1:4000 (log: logs\proxy.log)" -ForegroundColor Green
            exit 0
        }
    } catch { }
    Start-Sleep -Milliseconds 750
}
Write-Host "The proxy did not respond in 90 s. See logs\proxy.log and logs\proxy.err.log." -ForegroundColor Red
exit 1
