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
    & $Python (Join-Path $ProjectDir 'run_all_tests.py')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    foreach ($Test in @('test_vi.js', 'test_chart_tools.js', 'test_workspace_math.js', 'test_stock_workspace.js')) {
        & node (Join-Path $ProjectDir $Test)
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
}

Write-Output 'X10_REPRODUCIBILITY_PASS'
