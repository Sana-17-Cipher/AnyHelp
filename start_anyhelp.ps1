param([switch]$NoBrowser, [switch]$PairAgain, [string]$ConfigPath = (Join-Path $PSScriptRoot "anyhelp.config.json"))
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/anyhelp-processes.ps1"

function Wait-Http($url, $entry) {
    # Cold Windows starts can take over 90 seconds. Still fail immediately on process exit.
    $deadline = [DateTime]::UtcNow.AddSeconds(240)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (-not (Get-OwnedProcess $entry)) { throw "$($entry.name) exited. See $runDir." }
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 60
            if ($response.StatusCode -eq 200) { return }
        } catch {}
        Start-Sleep -Milliseconds 500
    }
    throw "Health check timed out for $url. See $runDir."
}

function Start-ServiceProcess($name, $file, $arguments, $directory) {
    $process = Start-Process -FilePath $file -ArgumentList $arguments -WorkingDirectory $directory -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $runDir "$name.log") -RedirectStandardError (Join-Path $runDir "$name.error.log")
    $entry = @{ name = $name; processId = $process.Id; started = $process.StartTime.ToUniversalTime().Ticks.ToString(); order = $managed.Count }
    $managed.Add($entry)
    ConvertTo-Json -InputObject @($managed.ToArray()) | Set-Content -LiteralPath $stateFile
    $entry
}

function Install-PythonDependencies($directory) {
    $python = Join-Path $directory '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        & python.exe -m venv (Join-Path $directory '.venv')
        if ($LASTEXITCODE) { throw "Could not create Python environment in $directory." }
    }
    $requirements = Join-Path $directory 'requirements.txt'
    $stamp = Join-Path $directory '.venv/anyhelp-requirements.sha256'
    $hash = (Get-FileHash -LiteralPath $requirements).Hash
    if (!(Test-Path -LiteralPath $stamp) -or ((Get-Content -LiteralPath $stamp) -ne $hash)) {
        & $python -m pip install -r $requirements | Out-Host
        if ($LASTEXITCODE) { throw "Dependency install failed in $directory." }
        Set-Content -LiteralPath $stamp -Value $hash
    }
    $python
}

$lock = Enter-AnyHelpLock
$managed = [Collections.Generic.List[object]]::new()
$environmentNames = @(
    'SUPABASE_URL', 'SUPABASE_KEY', 'SUPABASE_SECRET_KEY', 'ALLOWED_EMAILS', 'ALLOWED_ORIGINS',
    'ANYHELP_WEB_URL', 'ANYHELP_URL', 'NEXT_PUBLIC_SUPABASE_URL',
    'NEXT_PUBLIC_SUPABASE_ANON_KEY', 'NEXT_PUBLIC_API_URL', 'NEXT_PUBLIC_WS_URL', 'ANYHELP_PROJECTS', 'ANYHELP_EXISTING_SESSIONS'
)
$previousEnvironment = @{}
foreach ($name in $environmentNames) {
    $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
try {
    if (@(Get-AnyHelpState | Where-Object { Get-OwnedProcess $_ }).Count) {
        throw 'AnyHelp is already managed by this launcher. Run stop_anyhelp.ps1 before restarting.'
    }

    if (!(Test-Path -LiteralPath $configPath) -and !$PSBoundParameters.ContainsKey('ConfigPath')) {
        $configPath = Join-Path $PSScriptRoot 'anyhelp.config.json'
    }
    if (!(Test-Path -LiteralPath $configPath)) { throw 'Copy anyhelp.config.example.json to anyhelp.config.json and fill in the Supabase settings.' }
    $config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
    $webPort = [int]$config.webPort
    $apiPort = [int]$config.apiPort
    if ($webPort -lt 1 -or $webPort -gt 65535 -or $apiPort -lt 1 -or $apiPort -gt 65535 -or $webPort -eq $apiPort) {
        throw 'Configure two distinct TCP ports between 1 and 65535.'
    }
    $ports = if ($config.hostedFrontend) { @($apiPort) } else { @($webPort, $apiPort) }
    $conflicts = Get-NetTCPConnection -State Listen -LocalPort $ports -ErrorAction SilentlyContinue
    if ($conflicts) {
        $details = ($conflicts | ForEach-Object { "port $($_.LocalPort), PID $($_.OwningProcess)" } | Sort-Object -Unique) -join '; '
        throw "AnyHelp ports already in use ($details). Stop those services or select different ports."
    }

    $localWeb = "http://localhost:$webPort"
    $localApi = "http://127.0.0.1:$apiPort"
    $webUrl = $localWeb
    $apiUrl = $localApi
    if ([bool]$config.webUrl -ne [bool]$config.apiUrl) { throw 'Set both public URLs or leave both blank for local use.' }
    if ($config.webUrl) {
        foreach ($url in @($config.webUrl, $config.apiUrl)) {
            $origin = [uri]$url
            if (!$origin.IsAbsoluteUri -or $origin.Scheme -ne 'https' -or $origin.AbsolutePath -ne '/' -or $origin.Query -or $origin.Fragment -or $origin.UserInfo) {
                throw 'Public URLs must be HTTPS origins without credentials, paths, queries or fragments.'
            }
        }
        $webUrl = $config.webUrl.TrimEnd('/')
        $apiUrl = $config.apiUrl.TrimEnd('/')
    }
    foreach ($field in @('supabaseUrl','supabasePublishableKey','supabaseSecretKey','allowedEmails')) {
        if ([string]::IsNullOrWhiteSpace($config.$field)) { throw "Missing configuration field $field." }
    }

    $backend = Join-Path $PSScriptRoot 'backend'
    $laptop = Join-Path $PSScriptRoot 'laptop-agent'
    $web = Join-Path $PSScriptRoot 'web'
    $backendPython = Install-PythonDependencies $backend
    $agentPython = Install-PythonDependencies $laptop
    if (!$config.hostedFrontend) {
    $node = (Get-Command node.exe).Source
    $lockHash = (Get-FileHash -LiteralPath (Join-Path $web 'package-lock.json')).Hash
    $nodeStamp = Join-Path $web 'node_modules/.anyhelp-lock.sha256'
    if (!(Test-Path -LiteralPath $nodeStamp) -or ((Get-Content -LiteralPath $nodeStamp) -ne $lockHash)) {
        Push-Location $web
        try {
            & npm.cmd ci --prefer-offline --no-audit --no-fund --fetch-retries=1
            if ($LASTEXITCODE) { throw 'Frontend dependency install failed.' }
            Set-Content -LiteralPath $nodeStamp -Value $lockHash
        } finally { Pop-Location }
    }

    } elseif (!$config.webUrl) { throw "Hosted mode requires HTTPS webUrl and apiUrl." }
    $env:SUPABASE_URL = $config.supabaseUrl
    $env:SUPABASE_KEY = $config.supabasePublishableKey
    $env:SUPABASE_SECRET_KEY = $config.supabaseSecretKey
    $env:ALLOWED_EMAILS = $config.allowedEmails
    $env:ALLOWED_ORIGINS = "$localWeb,http://127.0.0.1:$webPort,$webUrl"
    if ($config.additionalWebOrigin) {
        $extra = [uri]$config.additionalWebOrigin
        if ($extra.Scheme -ne 'https' -or $extra.AbsolutePath -ne '/' -or $extra.UserInfo -or $extra.Query -or $extra.Fragment) {
            throw 'Expected a single HTTPS frontend origin.'
        }
        $env:ALLOWED_ORIGINS += ',' + $extra.GetLeftPart([System.UriPartial]::Authority)
    }
    $env:ANYHELP_WEB_URL = $webUrl
    $api = Start-ServiceProcess 'backend' $backendPython "-u -m uvicorn main:app --host 127.0.0.1 --port $apiPort" $backend
    Remove-Item Env:SUPABASE_SECRET_KEY,Env:ALLOWED_EMAILS -ErrorAction SilentlyContinue
    Wait-Http "$localApi/health" $api

    $env:NEXT_PUBLIC_SUPABASE_URL = $config.supabaseUrl
    $env:NEXT_PUBLIC_SUPABASE_ANON_KEY = $config.supabasePublishableKey
    $env:NEXT_PUBLIC_API_URL = $apiUrl
    $env:NEXT_PUBLIC_WS_URL = $apiUrl -replace '^http', 'ws'
    if (!$config.hostedFrontend) {
    $frontend = Start-ServiceProcess 'frontend' $node "node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port $webPort" $web
    Wait-Http "http://127.0.0.1:$webPort/manifest.webmanifest" $frontend
    Wait-Http "http://127.0.0.1:$webPort/" $frontend
    }
    # The agent and FastAPI share this host. Keep the local link independent of DNS and VPN availability.
    $env:ANYHELP_URL = "ws://127.0.0.1:$apiPort"
    if (!$NoBrowser) { Start-Process $webUrl }
    if ($null -ne $config.projects) { $env:ANYHELP_PROJECTS = ConvertTo-Json -InputObject $config.projects -Compress }
    if ($null -ne $config.existingSessions) { $env:ANYHELP_EXISTING_SESSIONS = ConvertTo-Json -InputObject @($config.existingSessions) -Compress }
    $agentArgs = if ($PairAgain) { '-u agent.py --repair' } else { '-u agent.py --auto' }
    $agent = Start-ServiceProcess 'laptop-agent' $agentPython $agentArgs $laptop
    $agentLog = Join-Path $runDir 'laptop-agent.log'
    $agentDeadline = [DateTime]::UtcNow.AddSeconds(20)
    $agentStatus = 'The laptop agent is still connecting.'
    while ([DateTime]::UtcNow -lt $agentDeadline) {
        if (-not (Get-OwnedProcess $agent)) { throw "Laptop agent exited. See $agentLog and laptop-agent.error.log." }
        $latest = Get-Content -LiteralPath $agentLog -Tail 10 -ErrorAction SilentlyContinue
        if ($latest -match '^Connected to AnyHelp') {
            $agentStatus = 'Laptop agent connected.'
            break
        }
        if ($latest -match '^Waiting for approval') {
            $agentStatus = 'Approve the laptop using its browser pairing page.'
            break
        }
        Start-Sleep -Milliseconds 400
    }
    if ($config.manageNgrok -eq $true) {
        try {
            Sync-AnyHelpTunnel -Config $config
            $healthUrl = $config.apiUrl.TrimEnd('/') + '/health'
            for ($attempt = 1; $attempt -le 5; $attempt++) {
                try {
                    $health = Invoke-RestMethod -Uri $healthUrl -Headers @{'ngrok-skip-browser-warning'='1'} -TimeoutSec 5
                    if ($health.status -eq 'ok') { break }
                } catch {}
                if ($attempt -eq 5) { throw 'Public health check failed' }
                Start-Sleep -Seconds 1
            }
        } catch {
            Write-Warning "Remote connection unavailable. Check ngrok.log and the configured API address. Local services remain running."
        }
    }
    Write-Host "AnyHelp is running at $webUrl. $agentStatus Logs are in $runDir."
} catch {
    if ($managed.Count) { Stop-OwnedProcesses $managed.ToArray() }
    throw
} finally {
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $previousEnvironment[$name], 'Process')
    }
    $lock.Dispose()
}


