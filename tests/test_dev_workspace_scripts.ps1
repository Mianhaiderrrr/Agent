$ErrorActionPreference = "Stop"

$scriptPaths = @(
    (Join-Path $PSScriptRoot "..\scripts\dev_workspace_safety.ps1"),
    (Join-Path $PSScriptRoot "..\scripts\start_dev_workspace.ps1"),
    (Join-Path $PSScriptRoot "..\scripts\update_dev_workspace.ps1")
)

foreach ($path in $scriptPaths) {
    $tokens = $null
    $errors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile(
        (Resolve-Path -LiteralPath $path).Path,
        [ref]$tokens,
        [ref]$errors
    )
    if ($errors.Count -gt 0) {
        $details = ($errors | ForEach-Object { $_.Message }) -join "; "
        throw "PowerShell parse failed for $path : $details"
    }
}

$updater = Get-Content -LiteralPath (Join-Path $PSScriptRoot "..\scripts\update_dev_workspace.ps1") -Raw
$bootstrap = Get-Content -LiteralPath (Join-Path $PSScriptRoot "..\scripts\start_dev_workspace.ps1") -Raw

$requiredUpdaterGuards = @(
    '@("status", "--porcelain",',
    'merge-base',
    '@("merge", "--ff-only",',
    '--ff-only',
    '@("bundle", "create",',
    '@("bundle", "verify",',
    'reset --hard',
    'LIVE_INSTALLATION=UNCHANGED',
    'ExpectedCommitSha',
    'Fetched branch does not match the installer-pinned commit',
    '*> $Log',
    '*> $CapturePath',
    '[IO.Path]::GetTempPath()'
)
foreach ($guard in $requiredUpdaterGuards) {
    if (-not $updater.Contains($guard)) { throw "Updater is missing required safety control: $guard" }
}
if ($updater.Contains('2>&1')) {
    throw "Updater must capture native Git streams without PowerShell stderr promotion."
}
if (-not $updater.Contains('Only the approved isolated development branch')) {
    throw "Updater does not enforce the development branch allowlist."
}
if (-not $bootstrap.Contains('agent-dev')) {
    throw "Bootstrapper does not use the stable isolated workspace location."
}
if (-not $bootstrap.Contains('ExpectedCommitSha') -or -not $bootstrap.Contains('Cloned branch HEAD does not match the installer-pinned commit')) {
    throw "Bootstrapper does not enforce installer-pinned commit identity."
}
if (-not $bootstrap.Contains('Reusing verified isolated workspace')) {
    throw "Bootstrapper cannot safely resume a previously created isolated workspace."
}
if (-not $bootstrap.Contains('*> $Log')) {
    throw "Bootstrapper does not safely capture native test output without PowerShell error promotion."
}

& (Join-Path $PSScriptRoot "test_autonomous_dev_worker_scripts.ps1")

Write-Output "DEV_WORKSPACE_SCRIPT_PARSE_TESTS=PASS"
Write-Output "DEV_WORKSPACE_UPDATE_GUARD_TESTS=PASS"
