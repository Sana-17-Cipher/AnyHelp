$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/screenpilot-processes.ps1"
$lock = Enter-ScreenPilotLock
try {
    Stop-OwnedProcesses (Get-ScreenPilotState)
    Write-Host 'ScreenPilot services stopped.'
} finally {
    $lock.Dispose()
}
