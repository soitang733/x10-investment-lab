$ErrorActionPreference = 'Stop'

$taskName = 'X10SSIDailyPipeline'
$projectDir = $PSScriptRoot
$scriptPath = Join-Path $projectDir 'run-ssi-pipeline.ps1'
$powerShell = (Get-Command powershell.exe).Source

if (-not (Test-Path -LiteralPath $scriptPath)) {
    throw "Không tìm thấy pipeline SSI: $scriptPath"
}

$action = New-ScheduledTaskAction `
    -Execute $powerShell `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$scriptPath`"" `
    -WorkingDirectory $projectDir
$trigger = New-ScheduledTaskTrigger -Daily -At '16:15'
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$principal = New-ScheduledTaskPrincipal `
    -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description 'Đồng bộ dữ liệu EOD SSI V3 và tái tính tín hiệu/backtest X10 hằng ngày lúc 16:15' `
    -Force

Write-Output "Đã tạo Scheduled Task: $taskName"
