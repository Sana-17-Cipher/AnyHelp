param([switch]$NoBrowser, [switch]$PairAgain, [string]$ConfigPath)
$parameters = @{NoBrowser = $NoBrowser; PairAgain = $PairAgain}
if ($ConfigPath) { $parameters.ConfigPath = $ConfigPath }
& "$PSScriptRoot/start_anyhelp.ps1" @parameters
