param([switch]$Live, [switch]$Background, [ValidateRange(1024,65535)][int]$Port=8870, [ValidateRange(1024,65535)][int]$WsPort=8871)
$ErrorActionPreference = 'Stop'
if ($Port -eq $WsPort) { throw 'HTTP and WebSocket ports must differ.' }
$projectRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$runDir = Join-Path $projectRoot '.local-run'
New-Item -ItemType Directory -Force -Path $runDir | Out-Null
$maintenancePath = Join-Path $runDir 'pipeline.lock'
try {
    $startupLease = [IO.File]::Open($maintenancePath, 'OpenOrCreate', 'ReadWrite', 'None')
} catch { throw 'X10 is updating market data. Wait for maintenance to finish before starting.' }
try {
$pythonExe = Join-Path $HOME '.venv/Scripts/python.exe'
$activate = Join-Path $HOME '.venv/Scripts/Activate.ps1'
if (!(Test-Path -LiteralPath $pythonExe)) { throw 'Python shared environment is missing; see RUN_X10_LOCAL.md.' }
& $activate
$env:PYTHON_DOTENV_DISABLED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$aiFile = Join-Path $runDir 'ai-user-encrypted.json'
if (Test-Path -LiteralPath $aiFile) {
    $aiRecord = Get-Content -LiteralPath $aiFile -Raw | ConvertFrom-Json
    if ($aiRecord.provider -ne 'X10_GEMINI_TAVILY') { throw 'Unexpected AI credential provider.' }
    foreach ($entry in $aiRecord.values.PSObject.Properties) {
        if ($entry.Name -notin @('GEMINI_API_KEY','GEMINI_FALLBACK_API_KEYS','GEMINI_MODEL','GEMINI_FALLBACK_MODEL','TAVILY_API_KEY')) { throw 'Unexpected AI configuration field.' }
        $plain = [Net.NetworkCredential]::new('', (ConvertTo-SecureString $entry.Value)).Password
        [Environment]::SetEnvironmentVariable($entry.Name, $plain, 'Process')
        $plain = $null
    }
}
if ($Live) {
    $credentialFile = Join-Path $runDir 'ssi-user-encrypted.json'
    if (Test-Path -LiteralPath $credentialFile) {
        $record = Get-Content -LiteralPath $credentialFile -Raw | ConvertFrom-Json
        if ($record.provider -ne 'SSI_FASTCONNECT_DATA') { throw 'Unexpected credential provider.' }
        foreach ($mapping in @(@('consumerId','SSI_CONSUMER_ID'),@('consumerSecret','SSI_CONSUMER_SECRET'))) {
            $secured = ConvertTo-SecureString $record.($mapping[0])
            $plain = [Net.NetworkCredential]::new('', $secured).Password
            [Environment]::SetEnvironmentVariable($mapping[1], $plain, 'Process')
            $plain = $null
        }
    }
    if (!$env:SSI_CONSUMER_ID -or !$env:SSI_CONSUMER_SECRET) { throw 'SSI Data credentials are not configured. Use configure-ssi.ps1 or provide them in this process environment.' }
}
try {
    $health = Invoke-RestMethod "http://127.0.0.1:$Port/v1/web/status" -TimeoutSec 2
    if ($health.data.server -eq 'ready') {
        $expected = if ($Live) { 'SSI' } else { 'DEMO' }
        if ($health.data.source -ne $expected) { throw "Port $Port already hosts X10 in another mode; stop that instance first." }
        Write-Output "X10 already ready: http://127.0.0.1:$Port"
        exit 0
    }
} catch [System.Net.WebException] { }
$arguments = @((Join-Path $projectRoot 'web_platform.py'), '--port', $Port, '--ws-port', $WsPort)
if ($Live) { $arguments += '--ssi' } else { $arguments += '--demo' }
if (!$Background) { $startupLease.Dispose(); Push-Location $projectRoot; try { & $pythonExe @arguments } finally { Pop-Location }; exit $LASTEXITCODE }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$launchArguments = @(('"' + $arguments[0] + '"')) + @($arguments | Select-Object -Skip 1)
$process = Start-Process -FilePath $pythonExe -ArgumentList $launchArguments -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runDir "$stamp.out.log") -RedirectStandardError (Join-Path $runDir "$stamp.err.log") -PassThru
Set-Content -LiteralPath (Join-Path $runDir 'server.pid') -Value $process.Id -Encoding ASCII
for ($attempt=0; $attempt -lt 40; $attempt++) {
    if ($process.HasExited) { throw 'X10 stopped during startup; inspect .local-run logs.' }
    try { $health=Invoke-RestMethod "http://127.0.0.1:$Port/v1/web/status" -TimeoutSec 2; if ($health.data.server -eq 'ready') { Write-Output "X10 ready: http://127.0.0.1:$Port"; exit 0 } } catch [System.Net.WebException] { }
    Start-Sleep -Milliseconds 500
}
throw 'Startup not yet verified; inspect the saved PID and logs before starting again.'
} finally { $startupLease.Dispose() }
