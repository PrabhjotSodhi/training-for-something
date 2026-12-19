# Installs uv if missing, then the newest TFS release wheel, then starts setup in the browser or this terminal.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Fail($message) { Write-Host $message; exit 1 }

Write-Host '1/4 Checking uv'
if (-not (Get-Command uv -CommandType Application -ErrorAction SilentlyContinue)) {
    try { irm https://astral.sh/uv/install.ps1 | iex } catch { Fail 'Could not install uv.' }
    $uvDir = if ($env:UV_INSTALL_DIR) { $env:UV_INSTALL_DIR } else { "$HOME\.local\bin" }
    $env:Path = "$uvDir;$env:Path"
}

Write-Host '2/4 Finding the newest TFS release'
# releases/latest skips pre-releases, so read the list instead.
$wheel = $null
try {
    $release = @(irm 'https://api.github.com/repos/PrabhjotSodhi/training-for-something/releases?per_page=1')[0]
    $wheel = ($release.assets | Where-Object { $_.name -like 'training_for_something_engine-*.whl' } | Select-Object -First 1).browser_download_url
} catch { }
if (-not $wheel) { Fail 'Could not find the newest TFS release.' }

Write-Host '3/4 Installing TFS'
$toolDir = uv tool dir
if ($LASTEXITCODE -or -not $toolDir) { Fail 'Could not find the uv tool folder.' }
$legacyPython = Join-Path $toolDir 'training-for-something\Scripts\python.exe'
$venv = Join-Path $env:LOCALAPPDATA 'TFS-Python'
$python = Join-Path $venv 'Scripts\python.exe'
$helperCommand = '^"?' + [regex]::Escape($legacyPython) + '"?\s+.*\s+"?mcp"?\s*$'
$direct = '^"?' + [regex]::Escape($python) + '"?\s+-m\s+tfs\s+mcp\s*$'
$toolNames = @{
    'claude' = 'Claude Code'; 'codex' = 'Codex'; 'opencode' = 'OpenCode'; 'grok' = 'Grok Build'
    'agy' = 'Google Antigravity CLI'; 'kiro-cli' = 'Kiro CLI'; 'pi' = 'Pi'; 'muse' = 'Meta Muse Code'
}

function Get-TfsHelperNames {
    $processes = @{}
    foreach ($process in Get-CimInstance Win32_Process -Property ProcessId,ParentProcessId,Name,CommandLine) {
        $processes[$process.ProcessId] = $process
    }
    foreach ($process in $processes.Values) {
        if ($process.CommandLine -match $direct) {
            $parent = $processes[$process.ParentProcessId]
        } elseif ($process.CommandLine -match $helperCommand) {
            $launcher = $processes[$process.ParentProcessId]
            if ($launcher.Name -ne 'tfs.exe') { continue }
            $parent = $processes[$launcher.ParentProcessId]
        } else { continue }
        $name = $toolNames[([string]$parent.Name -replace '\.exe$')]
        if ($name) { $name } else { 'An AI tool' }
    }
}

$announced = @()
while ($names = @(Get-TfsHelperNames | Sort-Object -Unique)) {
    foreach ($name in $names) {
        if ($name -notin $announced) { Write-Host "$name is using TFS. Close it, and the install continues." }
    }
    $announced = $names
    Start-Sleep -Seconds 1
}
if (-not (Test-Path -LiteralPath $python)) {
    uv venv --no-managed-python --no-python-downloads --python '>=3.12' $venv
    if ($LASTEXITCODE) { Fail 'Install Python 3.12 or newer from python.org and rerun this installer.' }
}
uv pip install --python $python $wheel
if ($LASTEXITCODE) { Fail 'Could not install TFS.' }
if (Test-Path -LiteralPath $legacyPython) {
    uv tool uninstall training-for-something
    if ($LASTEXITCODE) { Fail 'TFS was installed. Close old TFS processes and rerun this installer to finish migration.' }
}

Write-Host '4/4 Starting python -m tfs setup'
$setup = @('setup', '--browser')
if (-not [Console]::IsInputRedirected) {
    try { $answer = Read-Host 'Set up in your browser? Press Enter, or type t to set up in this terminal' } catch { $answer = '' }
    if ($answer -eq 't') { $setup = @('setup') }
}
& $python -m tfs @setup
exit $LASTEXITCODE
