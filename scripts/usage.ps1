# Shows spent OpenCode Go quota (5 h window, week, month).
# The /v1/usage endpoint does not spend quota.  -Raw shows the full JSON.
param([switch]$Raw)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
. "$PSScriptRoot\_env.ps1"
Import-DotEnv -Path (Resolve-DotEnvPath -Root $root)

$headers = @{ Authorization = "Bearer $env:OPENCODE_API_KEY" }
try {
    $r = Invoke-RestMethod -Uri 'https://opencode.ai/inference/go/v1/usage' -Headers $headers -TimeoutSec 20
} catch {
    Write-Host "Failed to get usage: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
if ($Raw) { $r | ConvertTo-Json -Depth 6; exit 0 }

Write-Host "OpenCode Go - quota usage" -ForegroundColor Cyan
$names = [ordered]@{ rolling = '5 h window'; weekly = 'Week'; monthly = 'Month' }
foreach ($k in $names.Keys) {
    $u = $r.usage.$k
    if (-not $u) { continue }
    $reset = ([datetime]$u.resetsAt).ToLocalTime()
    $left = $reset - (Get-Date)
    $inTxt = if ($left.TotalHours -ge 24) { '{0:N0} d' -f $left.TotalDays } else { '{0}h{1:00}' -f [int][math]::Floor($left.TotalHours), $left.Minutes }
    $color = if ($u.status -ne 'ok') { 'Red' } elseif ($u.percent -ge 80) { 'Yellow' } else { 'Green' }
    Write-Host ("  {0,-11} {1,3}%  {2,-13} reset {3:dd/MM HH:mm} (in {4})" -f $names[$k], $u.percent, $u.status, $reset, $inTxt) -ForegroundColor $color
}
