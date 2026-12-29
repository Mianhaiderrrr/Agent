# Creates and tests an isolated JARVIS development workspace.
# This script never modifies the live installation.
[CmdletBinding()]
param(
    [string]$RepositoryUrl = "https://github.com/Mianhaiderrrr/Agent.git",
    [string]$Branch = "agent/autonomous-development-pipeline",
    [string]$WorkspaceRoot = (Join-Path $env:LOCALAPPDATA "CreatorStudioAI\dev-workspaces"),
    [string]$LiveRoot = "C:\CreatorStudioAI\agent",
    [string]$ExpectedCommitSha = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

function Invoke-Checked {
    param([string]$FilePath, [string[]]$Arguments, [string]$Failure)
    # Native tools (notably git clone) write normal progress to stderr. In Windows
    # PowerShell 5.1, ErrorActionPreference=Stop can promote that stream to a
    # terminating NativeCommandError. Temporarily use Continue and trust the
    # process exit code, which is the authoritative success signal.
    $PreviousErrorActionPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $FilePath @Arguments
        $NativeExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $PreviousErrorActionPreference
    }
    if ($NativeExitCode -ne 0) { throw "$Failure (exit code $NativeExitCode)" }
}

if ($RepositoryUrl -ne "https://github.com/Mianhaiderrrr/Agent.git") {
    throw "Repository URL is not on the allowlist."
}
if ($Branch -ne "agent/autonomous-development-pipeline") {
    throw "Only the approved isolated development branch can be bootstrapped."
}
if ($ExpectedCommitSha -and $ExpectedCommitSha -notmatch '^[0-9a-f]{40}$') {
    throw "ExpectedCommitSha must be a full 40-character commit hash."
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "Git for Windows is required."
}

$PythonCommand = Get-Command py -ErrorAction SilentlyContinue
if ($PythonCommand) {
    $Python = $PythonCommand.Source
    $PythonArgs = @("-3.12")
    & $Python @PythonArgs --version
    if ($LASTEXITCODE -ne 0) { throw "Python 3.12 is required." }
} else {
    $PythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCommand) { throw "Python 3.12 is required." }
    $Python = $PythonCommand.Source
    $PythonArgs = @()
    $Version = & $Python --version 2>&1
    if ($Version -notmatch "Python 3\.12\.") { throw "Python 3.12 is required; found $Version." }
}

. (Join-Path $PSScriptRoot "dev_workspace_safety.ps1")
$ResolvedWorkspaceRoot = Assert-SeparateWorkspacePath -WorkspaceRoot $WorkspaceRoot -LiveRoot $LiveRoot
Assert-NoReparsePointInPath -Path $ResolvedWorkspaceRoot
Assert-NoReparsePointInPath -Path $LiveRoot

$null = New-Item -ItemType Directory -Path $ResolvedWorkspaceRoot -Force
$Workspace = Join-Path $ResolvedWorkspaceRoot "agent-dev"
$CreatedByThisRun = $false
try {
    if (Test-Path -LiteralPath $Workspace) {
        if (-not (Test-Path -LiteralPath (Join-Path $Workspace ".git"))) {
            throw "Existing workspace is not a Git repository. It was left untouched: $Workspace"
        }
        $ExistingOrigin = (& git -C $Workspace remote get-url origin).Trim()
        if ($LASTEXITCODE -ne 0 -or $ExistingOrigin -ne $RepositoryUrl) {
            throw "Existing workspace origin failed verification. It was left untouched."
        }
        $ExistingBranch = (& git -C $Workspace branch --show-current).Trim()
        if ($LASTEXITCODE -ne 0 -or $ExistingBranch -ne $Branch) {
            throw "Existing workspace branch failed verification. It was left untouched."
        }
        $ExistingHead = (& git -C $Workspace rev-parse HEAD).Trim()
        if ($LASTEXITCODE -ne 0 -or ($ExpectedCommitSha -and $ExistingHead -ne $ExpectedCommitSha)) {
            throw "Existing workspace commit failed pinned verification. It was left untouched."
        }
        $ExistingStatus = @(& git -C $Workspace status --porcelain)
        if ($LASTEXITCODE -ne 0 -or $ExistingStatus.Count -gt 0) {
            throw "Existing workspace has local changes. It was left untouched."
        }
        Write-Host "Reusing verified isolated workspace: $Workspace"
    } else {
        Write-Host "Creating isolated workspace: $Workspace"
        Invoke-Checked -FilePath "git" -Arguments @("clone", "--single-branch", "--branch", $Branch, $RepositoryUrl, $Workspace) -Failure "Git clone failed"
        $CreatedByThisRun = $true
    }

    Push-Location $Workspace
    try {
        $Origin = (& git remote get-url origin).Trim()
        if ($LASTEXITCODE -ne 0 -or $Origin -ne $RepositoryUrl) {
            throw "Cloned workspace origin does not match the repository allowlist."
        }
        $CheckedOutBranch = (& git branch --show-current).Trim()
        if ($LASTEXITCODE -ne 0 -or $CheckedOutBranch -ne $Branch) {
            throw "Cloned workspace is not on the approved development branch."
        }
        $Head = (& git rev-parse HEAD).Trim()
        if ($LASTEXITCODE -ne 0 -or $Head -notmatch '^[0-9a-f]{40}$') {
            throw "Could not verify the checked-out commit."
        }
        if ($ExpectedCommitSha -and $Head -ne $ExpectedCommitSha) {
            throw "Cloned branch HEAD does not match the installer-pinned commit. Refusing to continue."
        }

        $VenvPython = Join-Path $Workspace ".venv\Scripts\python.exe"
        Invoke-Checked -FilePath $Python -Arguments ($PythonArgs + @("-m", "venv", ".venv")) -Failure "Virtual environment creation failed"
        if (-not (Test-Path -LiteralPath $VenvPython)) {
            throw "Virtual environment Python was not created."
        }

        $Log = Join-Path $Workspace "dev-workspace-test.log"
        Write-Host "Installing free project/test dependencies..."
        Invoke-Checked -FilePath $VenvPython -Arguments @("-m", "pip", "install", "--upgrade", "pip") -Failure "pip upgrade failed"
        Invoke-Checked -FilePath $VenvPython -Arguments @("-m", "pip", "install", "-r", "requirements-test.txt") -Failure "Dependency installation failed"
        Write-Host "Compiling Python modules..."
        Invoke-Checked -FilePath $VenvPython -Arguments @("-m", "compileall", "-q", "app", "tests") -Failure "Python compilation failed"
        Write-Host "Running complete regression suite..."
        & $VenvPython -m unittest discover -s tests -v *> $Log
        $TestExitCode = $LASTEXITCODE
        Get-Content -LiteralPath $Log -Tail 25
        if ($TestExitCode -ne 0) {
            throw "Regression suite failed with exit code $TestExitCode. Review $Log"
        }

        Write-Host "ISOLATED_WORKSPACE_TESTS=PASS"
        Write-Host "BRANCH=$Branch"
        Write-Host "COMMIT=$Head"
        Write-Host "WORKSPACE=$Workspace"
        Write-Host "TEST_LOG=$Log"
        Write-Host "LIVE_INSTALLATION=UNCHANGED"
    } finally {
        Pop-Location
    }
} catch {
    Write-Warning ("Setup failed: " + $_.Exception.Message)
    if ($CreatedByThisRun) {
        Write-Warning "The isolated workspace was retained for diagnosis. The live installation was not touched."
    }
    throw
}
