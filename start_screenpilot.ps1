param([switch]$NoBrowser, [switch]$PairAgain, [string]$ConfigPath = (Join-Path $PSScriptRoot "screenpilot.config.json"))
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/screenpilot-processes.ps1"

function Wait-Http($url, $entry) {
    $deadline = [DateTime]::UtcNow.AddSeconds(90)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (-not (Get-OwnedProcess $entry)) { throw "$($entry.name) exited. See $runDir." }
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 5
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
    $stamp = Join-Path $directory '.venv/screenpilot-requirements.sha256'
    $hash = (Get-FileHash -LiteralPath $requirements).Hash
    if (!(Test-Path -LiteralPath $stamp) -or ((Get-Content -LiteralPath $stamp) -ne $hash)) {
        & $python -m pip install -r $requirements | Out-Host
        if ($LASTEXITCODE) { throw "Dependency install failed in $directory." }
        Set-Content -LiteralPath $stamp -Value $hash
    }
    $python
}

$lock = Enter-ScreenPilotLock
$managed = [Collections.Generic.List[object]]::new()
try {
    if (@(Get-ScreenPilotState | Where-Object { Get-OwnedProcess $_ }).Count) {
        throw 'ScreenPilot is already managed by this launcher. Run stop_screenpilot.ps1 before restarting.'
    }

    if (!(Test-Path -LiteralPath $configPath)) { throw 'Copy screenpilot.config.example.json to screenpilot.config.json and fill in the Supabase settings.' }
    $config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
    $webPort = [int]$config.webPort
    $apiPort = [int]$config.apiPort
    if ($webPort -notin (1..65535) -or $apiPort -notin (1..65535) -or $webPort -eq $apiPort) {
        throw 'Configure two distinct TCP ports between 1 and 65535.'
    }
    $conflicts = Get-NetTCPConnection -State Listen -LocalPort $webPort,$apiPort -ErrorAction SilentlyContinue
    if ($conflicts) {
        $details = ($conflicts | ForEach-Object { "port $($_.LocalPort), PID $($_.OwningProcess)" } | Sort-Object -Unique) -join '; '
        throw "ScreenPilot ports already in use ($details). Stop those services or select different ports."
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
    $node = (Get-Command node.exe).Source
    $lockHash = (Get-FileHash -LiteralPath (Join-Path $web 'package-lock.json')).Hash
    $nodeStamp = Join-Path $web 'node_modules/.screenpilot-lock.sha256'
    if (!(Test-Path -LiteralPath $nodeStamp) -or ((Get-Content -LiteralPath $nodeStamp) -ne $lockHash)) {
        Push-Location $web
        try {
            & npm.cmd ci
            if ($LASTEXITCODE) { throw 'Frontend dependency install failed.' }
            Set-Content -LiteralPath $nodeStamp -Value $lockHash
        } finally { Pop-Location }
    }

    $env:SUPABASE_URL = $config.supabaseUrl
    $env:SUPABASE_KEY = $config.supabasePublishableKey
    $env:SUPABASE_SECRET_KEY = $config.supabaseSecretKey
    $env:ALLOWED_EMAILS = $config.allowedEmails
    $env:ALLOWED_ORIGINS = "$localWeb,http://127.0.0.1:$webPort,$webUrl"
    $env:SCREENPILOT_WEB_URL = $webUrl
    $api = Start-ServiceProcess 'backend' $backendPython "-u -m uvicorn main:app --host 127.0.0.1 --port $apiPort" $backend
    Remove-Item Env:SUPABASE_SECRET_KEY,Env:ALLOWED_EMAILS -ErrorAction SilentlyContinue
    Wait-Http "$localApi/health" $api

    $env:NEXT_PUBLIC_SUPABASE_URL = $config.supabaseUrl
    $env:NEXT_PUBLIC_SUPABASE_ANON_KEY = $config.supabasePublishableKey
    $env:NEXT_PUBLIC_API_URL = $apiUrl
    $env:NEXT_PUBLIC_WS_URL = $apiUrl -replace '^http', 'ws'
    $frontend = Start-ServiceProcess 'frontend' $node "node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port $webPort" $web
    Wait-Http "http://127.0.0.1:$webPort/manifest.webmanifest" $frontend
    Wait-Http "http://127.0.0.1:$webPort/" $frontend
    if ($config.webUrl) {
        Wait-Http "$webUrl/manifest.webmanifest" $frontend
        Wait-Http "$apiUrl/health" $api
    }

    $env:SCREENPILOT_URL = $env:NEXT_PUBLIC_WS_URL
    if (!$NoBrowser) { Start-Process $webUrl }
    $agentArgs = if ($PairAgain) { '-u agent.py --repair' } else { '-u agent.py --auto' }
    $agent = Start-ServiceProcess 'laptop-agent' $agentPython $agentArgs $laptop
    Start-Sleep -Milliseconds 800
    if (-not (Get-OwnedProcess $agent)) { throw "Laptop agent exited. See $runDir." }
    Write-Host "ScreenPilot is running at $webUrl. Service logs are in $runDir."
} catch {
    if ($managed.Count) { Stop-OwnedProcesses $managed.ToArray() }
    throw
} finally {
    $lock.Dispose()
}

