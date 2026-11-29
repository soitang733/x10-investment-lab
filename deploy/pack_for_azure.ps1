param(
    [string]$AzureDomain = "x10-lab.eastasia.cloudapp.azure.com",
    [string]$VercelDomain = "",
    [bool]$PruneCopy = $true
)

$ErrorActionPreference = "Stop"
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
Set-Location -LiteralPath $projectRoot

# 1. Update vercel.json destinations to match the chosen Azure domain
$vercelPath = Join-Path $projectRoot "vercel.json"
if (Test-Path -LiteralPath $vercelPath) {
    $vRaw = Get-Content -LiteralPath $vercelPath -Raw -Encoding UTF8
    $vUpdated = [Regex]::Replace($vRaw, 'https://[^/"\s]+\.cloudapp\.azure\.com', "https://$AzureDomain")
    if ($vUpdated -ne $vRaw) {
        [IO.File]::WriteAllText($vercelPath, $vUpdated, [System.Text.UTF8Encoding]::new($false))
        Write-Host "Updated vercel.json backend destination -> https://$AzureDomain"
    }
}

# 2. Stage clean deployment tree without modifying original local data
$stageDir = Join-Path ([IO.Path]::GetTempPath()) ("x10-azure-stage-" + [Guid]::NewGuid().ToString("N"))
$outArchive = Join-Path $projectRoot "deploy\x10-azure-bundle.tar.gz"
New-Item -ItemType Directory -Force -Path $stageDir | Out-Null

$excludeDirs = @(
    ".runtime", ".local-run", ".venv", ".git", ".vscode", "__pycache__",
    "scraper_output", "demo_data", "handoff", "submission_dist", "tests",
    "outputs", "tmp", "supabase_bundle"
)

Write-Host "Staging clean application & analysis_data into $stageDir..."
$robocopyArgs = @(
    $projectRoot, $stageDir, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NC", "/NS",
    "/XD"
) + $excludeDirs + @(
    "/XF", "*.tar.gz", "*.pem", "*.log", ".env", ".env.*", "test_*.py", "*.sqlite-shm", "*.sqlite-wal", "data_update.lock", "telegram_bot.lock", ".daily_eod.lock"
)
& robocopy @robocopyArgs | Out-Null
if ($LASTEXITCODE -gt 7) {
    throw "Robocopy staging failed with exit code $LASTEXITCODE"
}

# 3. Shrink ONLY the staged copy of web_platform.sqlite
if ($PruneCopy) {
    $pythonExe = Join-Path $HOME ".venv\Scripts\python.exe"
    if (!(Test-Path -LiteralPath $pythonExe)) { $pythonExe = "python" }
    $stagedAnalysis = Join-Path $stageDir "analysis_data"
    Write-Host "Pruning >7d realtime tick logs & running VACUUM on staged copy only..."
    & $pythonExe (Join-Path $stageDir "deploy\daily_eod_job.py") --data-dir $stagedAnalysis --prune-only --prune-realtime-days 7 --vacuum-web-db
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to prune staged web_platform.sqlite"
    }
}

# 4. Pack archive using Windows tar.exe (fallback to Python tarfile)
if (Test-Path -LiteralPath $outArchive) { Remove-Item -LiteralPath $outArchive -Force }
$tarCmd = Get-Command tar.exe -ErrorAction SilentlyContinue
if ($tarCmd) {
    Write-Host "Creating archive $outArchive via tar.exe..."
    & tar.exe -czf $outArchive -C $stageDir .
    if ($LASTEXITCODE -ne 0) { throw "tar.exe failed with exit code $LASTEXITCODE" }
} else {
    $pythonExe = Join-Path $HOME ".venv\Scripts\python.exe"
    if (!(Test-Path -LiteralPath $pythonExe)) { $pythonExe = "python" }
    & $pythonExe -c "import tarfile, pathlib; s=pathlib.Path(r'$stageDir'); t=tarfile.open(r'$outArchive','w:gz'); [t.add(p, arcname=p.relative_to(s).as_posix()) for p in s.rglob('*')]; t.close()"
    if ($LASTEXITCODE -ne 0) { throw "Python tarfile failed" }
}

Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
$mb = [math]::Round((Get-Item -LiteralPath $outArchive).Length / 1MB, 1)
Write-Host ""
Write-Host "DONE! Created bundle: $outArchive ($mb MB)"
Write-Host ""
Write-Host "Next commands:"
Write-Host "1. Upload to Azure VM:"
Write-Host "   scp -i `"$HOME\.ssh\vm-x10-lab_key.pem`" `"$outArchive`" azureuser@${AzureDomain}:~/"
Write-Host "2. SSH & install on Azure VM:"
Write-Host "   ssh -i `"$HOME\.ssh\vm-x10-lab_key.pem`" azureuser@${AzureDomain}"
$vercelArg = if ($VercelDomain) { " $VercelDomain" } else { "" }
Write-Host "   sudo mkdir -p /opt/x10 && sudo tar -xzf ~/x10-azure-bundle.tar.gz -C /opt/x10 && sudo bash /opt/x10/deploy/setup_azure_vm.sh ${AzureDomain}${vercelArg}"
Write-Host "3. Deploy Vercel frontend:"
Write-Host "   npx vercel --prod"
