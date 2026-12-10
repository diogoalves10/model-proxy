# Regista uma tarefa agendada que arranca o proxy, escondido, em cada login.
# Correr uma vez:   .\scripts\install-autostart.ps1
# Remover:          .\scripts\install-autostart.ps1 -Uninstall
# Logs do proxy:    logs\proxy.log

param([switch]$Uninstall)

$TaskName = 'model-proxy'
$root = (Resolve-Path "$PSScriptRoot\..").Path

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Tarefa '$TaskName' removida."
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

Register-ScheduledTask -TaskName $TaskName -Description 'Proxy LiteLLM (OpenCode Go) em 127.0.0.1:4000' `
    -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null

Start-ScheduledTask -TaskName $TaskName
Write-Host "Tarefa '$TaskName' registada e arrancada. Testa com: .\scripts\smoke-test.ps1"
