param([switch]$FromStdin)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'This credential helper uses Windows user encryption.' }
$runDir = Join-Path $PSScriptRoot '.local-run'
New-Item -ItemType Directory -Force -Path $runDir | Out-Null
if ($FromStdin) {
    $inputRecord = [Console]::In.ReadToEnd() | ConvertFrom-Json
    if (!$inputRecord.consumerID -or !$inputRecord.consumerSecret) { throw 'Missing SSI Data credentials.' }
    $consumerId = ConvertTo-SecureString ([string]$inputRecord.consumerID) -AsPlainText -Force
    $consumerSecret = ConvertTo-SecureString ([string]$inputRecord.consumerSecret) -AsPlainText -Force
    $inputRecord = $null
} else {
    $consumerId = Read-Host 'SSI FastConnect Data Consumer ID' -AsSecureString
    $consumerSecret = Read-Host 'SSI FastConnect Data Consumer Secret' -AsSecureString
}
if ($consumerId.Length -eq 0 -or $consumerSecret.Length -eq 0) { throw 'Both fields are required.' }
$record = @{ provider = 'SSI_FASTCONNECT_DATA'; consumerId = (ConvertFrom-SecureString $consumerId); consumerSecret = (ConvertFrom-SecureString $consumerSecret) }
$record | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runDir 'ssi-user-encrypted.json') -Encoding UTF8
Write-Output 'Saved encrypted credentials for this Windows user. No private key or trading permission is needed for this data connection.'
