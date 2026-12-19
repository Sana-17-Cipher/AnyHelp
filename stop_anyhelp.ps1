$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/anyhelp-processes.ps1"
$lock = Enter-AnyHelpLock
try {
    $tunnel = Get-AnyHelpTunnel
    if ($tunnel) { Stop-Process -InputObject $tunnel -ErrorAction Stop }
    Stop-OwnedProcesses (Get-AnyHelpState)
    Write-Host 'AnyHelp services stopped.'
} finally {
    $lock.Dispose()
}

