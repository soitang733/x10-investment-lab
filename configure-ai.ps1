# Stores NEW Gemini/Tavily keys with Windows DPAPI (current user only). Values are never printed.
# Default: hidden prompts (SecureString). -SourceEnv imports from an .env file you explicitly name.
# -Remove deletes the stored AI configuration. Restart X10 afterwards (stop-x10.ps1; start-x10.ps1 -Live -Background).
param([string]$SourceEnv, [switch]$Remove, [switch]$Status)
$ErrorActionPreference = 'Stop'
$runDir = Join-Path $PSScriptRoot '.local-run'
$target = Join-Path $runDir 'ai-user-encrypted.json'
if ($Status) {
    if (!(Test-Path -LiteralPath $target)) { Write-Output 'AI configuration: not stored.'; exit 0 }
    $names = (Get-Content -LiteralPath $target -Raw | ConvertFrom-Json).values.PSObject.Properties.Name
    Write-Output ('AI configuration stored for: ' + ($names -join ', ') + ' (values hidden).'); exit 0
}
if ($Remove) { Remove-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue; Write-Output 'AI configuration removed.'; exit 0 }
$allowed = @('GEMINI_API_KEY','GEMINI_FALLBACK_API_KEYS','GEMINI_MODEL','GEMINI_FALLBACK_MODEL','TAVILY_API_KEY')
$secured = @{}
if ($SourceEnv) {
    $sourceFile = [IO.Path]::GetFullPath($SourceEnv)
    if (!(Test-Path -LiteralPath $sourceFile -PathType Leaf)) { throw 'Configuration file was not found.' }
    foreach ($line in [IO.File]::ReadAllLines($sourceFile)) {
        if ($line -match '^\s*(?:export\s+)?([A-Z_]+)\s*=\s*(.*)$' -and $allowed -contains $Matches[1]) {
            $value = $Matches[2].Trim()
            if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) { $value = $value.Substring(1,$value.Length-2) }
            if ($value -and $value -notmatch '^(replace_|your_)') { $secured[$Matches[1]] = ConvertFrom-SecureString (ConvertTo-SecureString $value -AsPlainText -Force) }
            $value = $null
        }
    }
} else {
    $gemini = Read-Host 'Gemini API key (hidden)' -AsSecureString
    if ($gemini.Length -gt 0) { $secured['GEMINI_API_KEY'] = ConvertFrom-SecureString $gemini }
    $tavily = Read-Host 'Tavily API key (hidden, Enter to skip)' -AsSecureString
    if ($tavily.Length -gt 0) { $secured['TAVILY_API_KEY'] = ConvertFrom-SecureString $tavily }
}
if (!$secured.ContainsKey('GEMINI_API_KEY') -and !$secured.ContainsKey('GEMINI_FALLBACK_API_KEYS')) { throw 'No Gemini credential supplied; nothing saved.' }
New-Item -ItemType Directory -Force -Path $runDir | Out-Null
@{provider='X10_GEMINI_TAVILY'; values=$secured} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $target -Encoding UTF8
Write-Output ('AI configuration saved with Windows DPAPI for: ' + ($secured.Keys -join ', ') + '. No values displayed. No provider was called.')
