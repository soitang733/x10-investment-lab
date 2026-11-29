param(
    [switch]$SkipInstall,
    [switch]$SkipTests,
    [string]$PythonPath = ''
)

$ErrorActionPreference = 'Stop'
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = if ($PythonPath) { $PythonPath } else { Join-Path $ProjectDir '.venv-repro\Scripts\python.exe' }
if ($PythonPath -and -not (Test-Path -LiteralPath $Python)) {
    throw "Không tìm thấy PythonPath: $Python"
}

if (-not (Test-Path -LiteralPath $Python)) {
    if ($SkipInstall) {
        $Launcher = Get-Command python -ErrorAction Stop
        $Python = $Launcher.Source
    } else {
        $Launcher = Get-Command py -ErrorAction SilentlyContinue
        if ($Launcher) {
            & $Launcher.Source -3 -m venv (Join-Path $ProjectDir '.venv-repro')
        } else {
            $Launcher = Get-Command python -ErrorAction Stop
            & $Launcher.Source -m venv (Join-Path $ProjectDir '.venv-repro')
        }
    }
}

if (-not $SkipInstall) {
    & $Python -m pip install -r (Join-Path $ProjectDir 'requirements-test.txt')
}

& $Python (Join-Path $ProjectDir 'reproduce.py')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if (-not $SkipTests) {
    & $Python -m unittest test_evidence_and_session test_account_google test_deploy_ready test_iboard_poller test_open_api test_web_platform test_ssi_v3 test_ssi_catalog test_ssi_pipeline test_discovery test_market_status test_ai_bridge test_app_security test_paper_trading test_foreign_intel test_liquidity_intel test_alert_rules test_data_lineage test_production_smoke -v
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    foreach ($Test in @('test_vi.js', 'test_chart_tools.js', 'test_workspace_math.js', 'test_stock_workspace.js')) {
        & node (Join-Path $ProjectDir $Test)
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
}

Write-Output 'X10_REPRODUCIBILITY_PASS'
