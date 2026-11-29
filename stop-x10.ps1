param()
$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$pidFile = Join-Path $projectRoot '.local-run/server.pid'
if (!(Test-Path -LiteralPath $pidFile)) { Write-Output 'No owned X10 background PID recorded.'; exit 0 }
$ownedPid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
$process = Get-CimInstance Win32_Process -Filter "ProcessId = $ownedPid"
if (!$process) { Write-Output 'The recorded X10 process has exited.'; exit 0 }
$scriptPath = Join-Path $projectRoot 'web_platform.py'
if (!$process.CommandLine -or !$process.CommandLine.Contains($scriptPath)) { throw 'PID no longer belongs to this X10 app; no process was stopped.' }
try {
    $ownedProcess = [Diagnostics.Process]::GetProcessById($ownedPid)
    $ownedProcess.Kill()
    if (!$ownedProcess.WaitForExit(5000)) { throw 'Owned X10 process did not stop within five seconds.' }
} catch [ArgumentException] {
    # It exited between the ownership check and termination.
}
Write-Output 'Stopped this X10 background instance.'
