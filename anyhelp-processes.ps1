$script:runDir = Join-Path $PSScriptRoot '.anyhelp-run'
$script:stateFile = Join-Path $runDir 'processes.json'
$script:tunnelFile = Join-Path $runDir 'ngrok.json'

function Get-AnyHelpTunnel {
    if (Test-Path -LiteralPath $tunnelFile) {
        $entry = Get-Content -LiteralPath $tunnelFile -Raw | ConvertFrom-Json
        $proc = Get-OwnedProcess $entry
        if ($proc -and $proc.ProcessName -eq 'ngrok') { $proc }
    }
}

function Sync-AnyHelpTunnel {
    param($Config)
    $cfg = $Config
    if (!$cfg) { $cfg = Get-Content -Raw -LiteralPath "$PSScriptRoot/anyhelp.config.json" | ConvertFrom-Json }
    if ($cfg.manageNgrok -ne $true -or (Get-AnyHelpTunnel)) { return }
    $backend = Get-AnyHelpState | Where-Object name -eq 'backend'
    if (!$backend -or !(Get-OwnedProcess $backend)) { return }
    $port = [int]$cfg.apiPort
    $exe = "$env:LOCALAPPDATA\Microsoft\WinGet\Links\ngrok.exe"
    if (!(Test-Path $exe)) { $exe = (Get-Command ngrok.exe -ErrorAction Stop).Source }
    $proc = Start-Process $exe -ArgumentList "http http://127.0.0.1:$port --inspect=false --log=stdout" -WindowStyle Hidden -PassThru -RedirectStandardOutput "$runDir/ngrok.log" -RedirectStandardError "$runDir/ngrok.error.log"
    @{processId=$proc.Id; started=$proc.StartTime.ToUniversalTime().Ticks.ToString()} | ConvertTo-Json | Set-Content -LiteralPath $tunnelFile
}

function Get-AnyHelpState {
    if (Test-Path -LiteralPath $stateFile) {
        # Windows PowerShell emits a JSON array as one pipeline object.
        $records = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
        foreach ($record in $records) { $record }
    }
}

function Get-OwnedProcess($entry) {
    $process = Get-Process -Id $entry.processId -ErrorAction SilentlyContinue
    $started = $process.StartTime
    if ($started -and $started.ToUniversalTime().Ticks.ToString() -eq $entry.started) {
        $process
    }
}

function Stop-OwnedProcesses($entries) {
    $remaining = @()
    foreach ($entry in @($entries | Sort-Object order -Descending)) {
        $process = Get-OwnedProcess $entry
        if ($process) {
            & taskkill.exe /PID $process.Id /T /F 2>&1 | Out-Null
            [void]$process.WaitForExit(5000)
            if (!$process.HasExited -and (Get-OwnedProcess $entry)) { $remaining += $entry }
        }
    }
    if ($remaining.Count) {
        ConvertTo-Json -InputObject $remaining | Set-Content -LiteralPath $stateFile
        throw 'Some AnyHelp services could not be stopped. Their process records were retained.'
    }
    if (Test-Path -LiteralPath $stateFile) { Remove-Item -LiteralPath $stateFile }
}

function Enter-AnyHelpLock {
    New-Item -ItemType Directory -Force $runDir | Out-Null
    try {
        [IO.File]::Open((Join-Path $runDir 'launcher.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch {
        throw 'Another AnyHelp startup or shutdown operation is running.'
    }
}
