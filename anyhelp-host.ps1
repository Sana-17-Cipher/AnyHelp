param([ValidateSet('Install','Uninstall','Start','Stop','Restart','Status')][string]$Action = 'Status')
$ErrorActionPreference = 'Stop'
$name = 'AnyHelp Host'
$script = Join-Path $PSScriptRoot 'anyhelp-watch.ps1'
if ($Action -eq 'Install') {
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $command = New-ScheduledTaskAction -Execute "$PSHOME\powershell.exe" -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -File `"$script`"" -WorkingDirectory $PSScriptRoot
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $name -Action $command -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
}
if ($Action -in 'Stop','Restart','Uninstall') {
    Stop-ScheduledTask -TaskName $name
    & "$PSScriptRoot/stop_anyhelp.ps1"
}
if ($Action -eq 'Uninstall') {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    return
}
if ($Action -in 'Start','Restart','Install') { Start-ScheduledTask -TaskName $name }
Get-ScheduledTask -TaskName $name | Select-Object TaskName,State
