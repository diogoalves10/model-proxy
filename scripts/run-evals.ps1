# Runs evals/run.py with the proxy key from .env. All arguments go to run.py.
#   .\scripts\run-evals.ps1 --models muse-ember
#   .\scripts\run-evals.ps1 --dry-run        (no .env, no network)
# Python gets LITELLM_MASTER_KEY and no other variable of .env; scripts/usage.ps1
# loads its own. The variables of the calling session are restored at the end.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
. "$PSScriptRoot\_env.ps1"

# PowerShell turns an unquoted a,b into an array: join it again for run.py.
$runArgs = @($args | ForEach-Object { if ($_ -is [array]) { $_ -join ',' } else { "$_" } })

$saved = @{}
$code = 1
$needEnv = $args -notcontains '--dry-run'
$envPath = $null
try {
    if ($needEnv) {
        $envPath = Resolve-DotEnvPath -Root $root
        if (-not (Test-Path -LiteralPath $envPath)) {
            # Guard BEFORE Import-DotEnv: its missing-file path does
            # "exit 1", which would bypass this finally restore and
            # kill the host session. Report the failure here and let
            # the finally block restore the saved variables.
            Write-Host ".env file not found: $envPath" -ForegroundColor Red
            Write-Host "Create it from .env.example and fill in the keys." -ForegroundColor Yellow
            $code = 1
        } else {
            # Names only, to know what to save, remove and restore.
            foreach ($line in Get-Content -LiteralPath $envPath) {
                if ($line -match '^\s*([^#=\s][^=]*?)\s*=') {
                    $saved[$Matches[1]] = [Environment]::GetEnvironmentVariable($Matches[1], 'Process')
                }
            }
            Import-DotEnv -Path $envPath
            foreach ($name in $saved.Keys) {
                if ($name -ne 'LITELLM_MASTER_KEY') {
                    [Environment]::SetEnvironmentVariable($name, $null, 'Process')
                }
            }
        }
    }
    if ((-not $needEnv) -or (Test-Path -LiteralPath $envPath)) {
        & (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $root 'evals\run.py') @runArgs
        $code = $LASTEXITCODE
    }
} finally {
    foreach ($name in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
    }
}
exit $code
