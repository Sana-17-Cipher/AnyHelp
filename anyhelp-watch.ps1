$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/anyhelp-processes.ps1"
New-Item -ItemType Directory -Force $runDir | Out-Null
while ($true) {
    try {
        $entries = @(Get-AnyHelpState)
        if (!$entries.Count) {
            & "$PSScriptRoot/start_anyhelp.ps1" -NoBrowser
        } elseif (@($entries | Where-Object { !(Get-OwnedProcess $_) }).Count) {
            $lastAgent = Get-Content (Join-Path $runDir 'laptop-agent.log') -Tail 4 -ErrorAction SilentlyContinue
            if (!@($entries | Where-Object { $_.name -ne 'laptop-agent' -and !(Get-OwnedProcess $_) }).Count -and $lastAgent -match 'Connection ended permanently|code expired') {
                throw 'Pairing needs attention. Restart the host when ready.'
            }
            & "$PSScriptRoot/stop_anyhelp.ps1"
            & "$PSScriptRoot/start_anyhelp.ps1" -NoBrowser
        }
    } catch {
        Add-Content (Join-Path $runDir 'watch.log') "$(Get-Date -Format o) $($_.Exception.Message)"
        Start-Sleep -Seconds 30
    }
    try {
        Sync-AnyHelpTunnel
    } catch {
        Add-Content (Join-Path $runDir 'watch.log') "$(Get-Date -Format o) Tunnel startup failed. Check ngrok installation and configuration."
    }
    Start-Sleep -Seconds 10
}

