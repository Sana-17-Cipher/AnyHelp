param([switch]$Disconnect)
$ErrorActionPreference = 'Stop'
$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
if (!(Test-Path $adb)) { $adb = (Get-Command adb.exe).Source }
$devices = @(& $adb devices | Where-Object { $_ -match '\tdevice$' })
if ($devices.Count -ne 1) { throw 'Connect one Android phone by USB, enable USB debugging and approve this laptop on the phone.' }
$config = Get-Content "$PSScriptRoot/../anyhelp.config.json" -Raw | ConvertFrom-Json
$ports = @([int]$config.webPort, [int]$config.apiPort)
foreach ($port in $ports) {
    if ($Disconnect) {
        & $adb -d reverse --remove "tcp:$port"
    } else {
        & $adb -d reverse --no-rebind "tcp:$port" "tcp:$port"
    }
    if ($LASTEXITCODE) { throw "Could not configure USB forwarding for port $port. Check adb reverse --list." }
}
if (!$Disconnect) {
    & $adb -d shell am start -a android.intent.action.VIEW -d "http://localhost:$($ports[0])"
}
