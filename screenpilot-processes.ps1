$script:runDir = Join-Path $PSScriptRoot '.screenpilot-run'
$script:stateFile = Join-Path $runDir 'processes.json'

function Get-ScreenPilotState {
    if (Test-Path -LiteralPath $stateFile) {
        Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
    }
}

function Get-OwnedProcess($entry) {
    $process = Get-Process -Id $entry.processId -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq $entry.started) {
        $process
    }
}

function Stop-OwnedProcesses($entries) {
    $remaining = @()
    foreach ($entry in @($entries | Sort-Object order -Descending)) {
        $process = Get-OwnedProcess $entry
        if ($process) {
            & taskkill.exe /PID $process.Id /T /F 2>&1 | Out-Null
            if (Get-OwnedProcess $entry) { $remaining += $entry }
        }
    }
    if ($remaining.Count) {
        ConvertTo-Json -InputObject $remaining | Set-Content -LiteralPath $stateFile
        throw 'Some ScreenPilot services could not be stopped. Their process records were retained.'
    }
    if (Test-Path -LiteralPath $stateFile) { Remove-Item -LiteralPath $stateFile }
}

function Enter-ScreenPilotLock {
    New-Item -ItemType Directory -Force $runDir | Out-Null
    try {
        [IO.File]::Open((Join-Path $runDir 'launcher.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch {
        throw 'Another ScreenPilot startup or shutdown operation is running.'
    }
}
