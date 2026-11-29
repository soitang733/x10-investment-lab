$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$runDir = Join-Path $projectRoot '.local-run'
New-Item -ItemType Directory -Force -Path $runDir | Out-Null
if ($args -contains '--analysis-dir') { throw 'This launcher publishes the default analysis_data only. Use Python directly for isolated custom outputs.' }
$lease = [IO.File]::Open((Join-Path $runDir 'pipeline.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
$resume = $false
$resumeLive = $false
$resumePort = 8870
$resumeWsPort = 8871
$shellExe = (Get-Command powershell.exe).Source
try {
$credFile = Join-Path $runDir 'ssi-user-encrypted.json'
if (!(Test-Path -LiteralPath $credFile)) { throw 'SSI Data credentials are not configured. Run configure-ssi.ps1 first.' }
$record = Get-Content -LiteralPath $credFile -Raw | ConvertFrom-Json
if ($record.provider -ne 'SSI_FASTCONNECT_DATA') { throw 'Unexpected credential provider.' }

$pythonExe = Join-Path $HOME '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $pythonExe)) { throw 'Python shared environment is missing; see RUN_X10_LOCAL.md.' }
$env:PYTHON_DOTENV_DISABLED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = (Join-Path $projectRoot '.runtime\pipeline-python') + ';' + (Join-Path $projectRoot '.runtime\ssi-v3-python') + ';' + $projectRoot

try {
    $scriptPath = Join-Path $projectRoot 'web_platform.py'
    $active = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($scriptPath) -and $_.Name -match '^python(w)?\.exe$' })
    if ($active.Count -gt 0) {
        $pidFile = Join-Path $runDir 'server.pid'
        if ($active.Count -ne 1 -or !(Test-Path -LiteralPath $pidFile) -or $active[0].ProcessId -ne [int]([IO.File]::ReadAllText($pidFile).Trim())) {
            throw 'An unowned or foreground X10 process is running. Stop it before maintenance.'
        }
        $command = $active[0].CommandLine
        $resumeLive = $command -match '(?:^|\s)--ssi(?:\s|$)'
        if ($command -match '--port\s+(\d+)') { $resumePort = [int]$Matches[1] }
        if ($command -match '--ws-port\s+(\d+)') { $resumeWsPort = [int]$Matches[1] }
        & $shellExe -NoProfile -File (Join-Path $projectRoot 'stop-x10.ps1')
        if ($LASTEXITCODE -ne 0) { throw 'Could not stop owned X10 server.' }
        $resume = $true
    }
    foreach ($mapping in @(@('consumerId','SSI_CONSUMER_ID'),@('consumerSecret','SSI_CONSUMER_SECRET'))) {
        $plain = [Net.NetworkCredential]::new('', (ConvertTo-SecureString $record.($mapping[0]))).Password
        [Environment]::SetEnvironmentVariable($mapping[1], $plain, 'Process')
        $plain = $null
    }
    Push-Location $projectRoot
    try {
        $stage = Join-Path $runDir ('analysis-stage-' + [Guid]::NewGuid().ToString('N'))
        $activeAnalysis = Join-Path $projectRoot 'analysis_data'
        if (Test-Path -LiteralPath $activeAnalysis) {
            Copy-Item -LiteralPath $activeAnalysis -Destination $stage -Recurse
        } else { New-Item -ItemType Directory -Path $stage | Out-Null }
        & $pythonExe -m x10web.ssi_pipeline @args --analysis-dir $stage
        if ($LASTEXITCODE -ne 0) { throw "SSI pipeline failed with exit code $LASTEXITCODE" }
        & $pythonExe validate_analysis_data.py --analysis-dir $stage
        if ($LASTEXITCODE -ne 0) { throw "Validation failed with exit code $LASTEXITCODE" }
        $backup = Join-Path $runDir ('analysis-backup-' + [Guid]::NewGuid().ToString('N'))
        if (Test-Path -LiteralPath $activeAnalysis) { Move-Item -LiteralPath $activeAnalysis -Destination $backup }
        try { Move-Item -LiteralPath $stage -Destination $activeAnalysis }
        catch {
            if (Test-Path -LiteralPath $backup) { Move-Item -LiteralPath $backup -Destination $activeAnalysis }
            throw
        }
    } finally {
        Pop-Location
    }
} finally {
    [Environment]::SetEnvironmentVariable('SSI_CONSUMER_ID', $null, 'Process')
    [Environment]::SetEnvironmentVariable('SSI_CONSUMER_SECRET', $null, 'Process')
}
} finally {
    $lease.Dispose()
    if ($resume) {
        $restartArgs = @('-NoProfile','-File',(Join-Path $projectRoot 'start-x10.ps1'),'-Background','-Port',$resumePort,'-WsPort',$resumeWsPort)
        if ($resumeLive) { $restartArgs += '-Live' }
        & $shellExe @restartArgs
        if ($LASTEXITCODE -ne 0) { throw 'Maintenance finished but the previous X10 server could not restart. Run start-x10.ps1 and inspect .local-run logs.' }
    }
}
