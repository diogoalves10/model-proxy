# Registers a scheduled task that starts the proxy, hidden, at each login.
# Run once:   .\scripts\install-autostart.ps1
# Remove:           .\scripts\install-autostart.ps1 -Uninstall
# Proxy logs:       logs\proxy.log

param([switch]$Uninstall)

$TaskName = 'model-proxy'
$root = (Resolve-Path "$PSScriptRoot\..").Path

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Task '$TaskName' removed."
    exit 0
}

New-Item -ItemType Directory -Force "$root\logs" | Out-Null

$arg = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass " +
       "-Command `"& '$root\scripts\start.ps1' *> '$root\logs\proxy.log'`""
$user = "$env:USERDOMAIN\$env:USERNAME"

$action    = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg -WorkingDirectory $root
$trigger   = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
                -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 `
                -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Description 'LiteLLM proxy (OpenCode Go) on 127.0.0.1:4000' `
    -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null

Start-ScheduledTask -TaskName $TaskName
Write-Host "Task '$TaskName' registered and started. Test with: .\scripts\smoke-test.ps1"
