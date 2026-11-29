param([ValidateSet('2','3')][string]$ApiVersion='3', [switch]$Sdk, [string]$Script)
$ErrorActionPreference = 'Stop'
$record = Get-Content -LiteralPath (Join-Path $PSScriptRoot '.local-run/ssi-user-encrypted.json') -Raw | ConvertFrom-Json
if ($record.provider -ne 'SSI_FASTCONNECT_DATA') { throw 'Unexpected credential provider.' }
$payload = @{}
$payload.consumerID = [Net.NetworkCredential]::new('', (ConvertTo-SecureString $record.consumerId)).Password
$payload.consumerSecret = [Net.NetworkCredential]::new('', (ConvertTo-SecureString $record.consumerSecret)).Password
$info = [Diagnostics.ProcessStartInfo]::new()
$info.FileName = Join-Path $HOME '.venv/Scripts/python.exe'
$probeFile = if ($Script) { $Script } elseif ($Sdk) { 'handoff/ssi-v3-sdk-probe.py' } else { 'handoff/ssi-readonly-probe.py' }
$info.Arguments = '"' + (Join-Path $PSScriptRoot $probeFile) + '" --api-version ' + $ApiVersion
$info.WorkingDirectory = $PSScriptRoot
$info.UseShellExecute = $false
$info.CreateNoWindow = $true
$info.RedirectStandardInput = $true
$info.RedirectStandardOutput = $true
$info.RedirectStandardError = $true
$process = [Diagnostics.Process]::new()
$process.StartInfo = $info
[void]$process.Start()
$process.StandardInput.Write(($payload | ConvertTo-Json -Compress))
$process.StandardInput.Close()
$payload.Clear()
$output = $process.StandardOutput.ReadToEnd()
$errorOutput = $process.StandardError.ReadToEnd()
$process.WaitForExit()
if ($process.ExitCode -ne 0) { throw 'SSI probe failed; raw diagnostic output suppressed.' }
Write-Output $output

