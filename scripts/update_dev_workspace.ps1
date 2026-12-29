# Fast-forward update for the isolated JARVIS development workspace.
# Refuses local edits and never targets the live installation.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Workspace,
    [string]$Branch = "agent/autonomous-development-pipeline",
    [string]$RepositoryUrl = "https://github.com/Mianhaiderrrr/Agent.git",
    [string]$LiveRoot = "C:\CreatorStudioAI\agent",
    [string]$ExpectedCommitSha = "",
    [string]$BackupRoot = (Join-Path $env:LOCALAPPDATA "CreatorStudioAI\dev-workspace-backups")
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# Python, pip, and other native tools may write normal progress/test output to stderr.
# Prevent PowerShell 7 from converting that stream into a terminating error.
$HadNativeCommandPreference = Test-Path Variable:\PSNativeCommandUseErrorActionPreference
if ($HadNativeCommandPreference) {
    $PreviousNativeCommandPreference = $PSNativeCommandUseErrorActionPreference
    $PSNativeCommandUseErrorActionPreference = $false
}

function Invoke-Git {
    param([string[]]$Arguments, [string]$Failure)
    $CapturePath = Join-Path ([IO.Path]::GetTempPath()) ("jarvis-git-" + [Guid]::NewGuid().ToString("N") + ".log")
    $PreviousErrorActionPreference = $ErrorActionPreference
    $HadNativePreference = Test-Path Variable:\PSNativeCommandUseErrorActionPreference
    if ($HadNativePreference) {
        $PreviousNativePreference = $PSNativeCommandUseErrorActionPreference
    }
    try {
        # Git commands such as "bundle verify" write successful diagnostics to stderr.
        # On newer PowerShell versions that stream can become a terminating error when
        # ErrorActionPreference is Stop, even when git exits with code 0.
        $ErrorActionPreference = "Continue"
        if ($HadNativePreference) {
            $PSNativeCommandUseErrorActionPreference = $false
        }
        & git -C $ResolvedWorkspace @Arguments *> $CapturePath
        $GitExitCode = $LASTEXITCODE
        $Output = ""
        if (Test-Path -LiteralPath $CapturePath) {
            $CapturedOutput = Get-Content -LiteralPath $CapturePath -Raw
            if ($null -ne $CapturedOutput) { $Output = [string]$CapturedOutput }
        }
        if ($GitExitCode -ne 0) {
            throw "$Failure (git exit $GitExitCode): $Output"
        }
        return $Output.Trim()
    } finally {
        $ErrorActionPreference = $PreviousErrorActionPreference
        if ($HadNativePreference) {
            $PSNativeCommandUseErrorActionPreference = $PreviousNativePreference
        }
        if (Test-Path -LiteralPath $CapturePath) {
            Remove-Item -LiteralPath $CapturePath -Force -ErrorAction SilentlyContinue
        }
    }
}

if ($RepositoryUrl -ne "https://github.com/Mianhaiderrrr/Agent.git") { throw "Repository URL is not on the allowlist." }
if ($Branch -ne "agent/autonomous-development-pipeline") { throw "Only the approved isolated development branch can be updated." }
if ($ExpectedCommitSha -and $ExpectedCommitSha -notmatch '^[0-9a-f]{40}$') { throw "ExpectedCommitSha must be a full 40-character commit hash." }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "Git for Windows is required." }

. (Join-Path $PSScriptRoot "dev_workspace_safety.ps1")
$ResolvedWorkspace = Get-NormalizedDirectoryPath -Path $Workspace
$ResolvedBackup = Assert-SeparateWorkspacePath -WorkspaceRoot $BackupRoot -LiveRoot $LiveRoot
$null = Assert-SeparateWorkspacePath -WorkspaceRoot $ResolvedWorkspace -LiveRoot $LiveRoot
$null = Assert-SeparateWorkspacePath -WorkspaceRoot $ResolvedBackup -LiveRoot $ResolvedWorkspace
Assert-NoReparsePointInPath -Path $ResolvedWorkspace
Assert-NoReparsePointInPath -Path $ResolvedBackup
if (-not (Test-Path -LiteralPath (Join-Path $ResolvedWorkspace ".git"))) { throw "Workspace is not a Git checkout." }

$LockPath = Join-Path (Split-Path -Parent $ResolvedWorkspace) "agent-dev-update.lock"
$Lock = $null
$Updated = $false
$OldHead = $null
$BackupFile = $null
try {
    $Lock = [IO.File]::Open($LockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    $Top = (Invoke-Git -Arguments @("rev-parse", "--show-toplevel") -Failure "Could not inspect workspace").Trim()
    if (-not [string]::Equals((Get-NormalizedDirectoryPath $Top), $ResolvedWorkspace, [StringComparison]::OrdinalIgnoreCase)) { throw "Git checkout root does not match the requested workspace." }
    $Origin = (Invoke-Git -Arguments @("remote", "get-url", "origin") -Failure "Could not inspect Git origin").Trim()
    if ($Origin -ne $RepositoryUrl) { throw "Workspace origin does not match the repository allowlist." }
    $CurrentBranch = (Invoke-Git -Arguments @("branch", "--show-current") -Failure "Could not inspect current branch").Trim()
    if ($CurrentBranch -ne $Branch) { throw "Workspace is not on the approved development branch." }

    $Status = @(Invoke-Git -Arguments @("status", "--porcelain", "--untracked-files=all") -Failure "Could not inspect workspace changes")
    if ($Status.Count -gt 0 -and -not [string]::IsNullOrWhiteSpace(($Status -join ""))) { throw "Workspace has local changes or untracked files. Update refused; inspect and preserve them first." }

    $OldHead = (Invoke-Git -Arguments @("rev-parse", "HEAD") -Failure "Could not read current commit").Trim()
    if ($OldHead -notmatch '^[0-9a-f]{40}$') { throw "Current commit identity is invalid." }

    $null = New-Item -ItemType Directory -Path $ResolvedBackup -Force
    $Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $BackupFile = Join-Path $ResolvedBackup "agent-dev-$Stamp.bundle"
    Invoke-Git -Arguments @("bundle", "create", $BackupFile, "--all") -Failure "Could not create pre-update Git backup" | Out-Null
    Invoke-Git -Arguments @("bundle", "verify", $BackupFile) -Failure "Pre-update Git backup verification failed" | Out-Null

    Invoke-Git -Arguments @("fetch", "origin", "refs/heads/${Branch}:refs/remotes/origin/${Branch}") -Failure "Could not fetch development branch" | Out-Null
    $RemoteHead = (Invoke-Git -Arguments @("rev-parse", "refs/remotes/origin/$Branch") -Failure "Could not read fetched commit").Trim()
    if ($RemoteHead -notmatch '^[0-9a-f]{40}$') { throw "Fetched commit identity is invalid." }
    if ($ExpectedCommitSha -and $RemoteHead -ne $ExpectedCommitSha) { throw "Fetched branch does not match the installer-pinned commit. No workspace files were changed." }

    & git -C $ResolvedWorkspace merge-base --is-ancestor $OldHead $RemoteHead
    if ($LASTEXITCODE -ne 0) { throw "Remote branch is not a fast-forward from this workspace. No files were changed." }
    if ($RemoteHead -eq $OldHead) {
        Write-Output "WORKSPACE_UPDATE=ALREADY_CURRENT"
        Write-Output "COMMIT=$OldHead"
        Write-Output "BACKUP=$BackupFile"
        return
    }

    Invoke-Git -Arguments @("merge", "--ff-only", "refs/remotes/origin/$Branch") -Failure "Fast-forward update failed" | Out-Null
    $Updated = $true
    $NewHead = (Invoke-Git -Arguments @("rev-parse", "HEAD") -Failure "Could not verify updated commit").Trim()
    if ($NewHead -ne $RemoteHead) { throw "Updated HEAD does not match fetched branch head." }

    $VenvPython = Join-Path $ResolvedWorkspace ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $VenvPython)) { throw "Workspace virtual environment is missing. Re-run start_dev_workspace.ps1." }
    $Log = Join-Path $ResolvedBackup "agent-dev-update-$Stamp.log"
    & $VenvPython -m pip install -r (Join-Path $ResolvedWorkspace "requirements-test.txt") *> $Log
    $DependencyExitCode = $LASTEXITCODE
    Get-Content -LiteralPath $Log -Tail 12
    if ($DependencyExitCode -ne 0) { throw "Dependency synchronization failed. See $Log" }

    & $VenvPython -m compileall -q (Join-Path $ResolvedWorkspace "app") (Join-Path $ResolvedWorkspace "tests") *> $Log
    $CompileExitCode = $LASTEXITCODE
    Get-Content -LiteralPath $Log -Tail 12
    if ($CompileExitCode -ne 0) { throw "Python compilation failed. See $Log" }

    Push-Location $ResolvedWorkspace
    try {
        & $VenvPython -m unittest discover -s tests -v *> $Log
        $TestExitCode = $LASTEXITCODE
        Get-Content -LiteralPath $Log -Tail 25
        if ($TestExitCode -ne 0) { throw "Regression suite failed. See $Log" }
    } finally { Pop-Location }

    Write-Output "WORKSPACE_UPDATE=PASS"
    Write-Output "OLD_COMMIT=$OldHead"
    Write-Output "NEW_COMMIT=$NewHead"
    Write-Output "BACKUP=$BackupFile"
    Write-Output "TEST_LOG=$Log"
    Write-Output "LIVE_INSTALLATION=UNCHANGED"
}
catch {
    $Failure = $_
    if ($Updated -and $OldHead) {
        try {
            & git -C $ResolvedWorkspace reset --hard $OldHead
            if ($LASTEXITCODE -ne 0) { throw "Git rollback command failed." }
            $Restored = (& git -C $ResolvedWorkspace rev-parse HEAD).Trim()
            if ($LASTEXITCODE -ne 0 -or $Restored -ne $OldHead) { throw "Git rollback verification failed." }
            Write-Warning "UPDATE_ROLLBACK=PASS; restored isolated workspace to $OldHead"
        } catch {
            Write-Error "UPDATE_ROLLBACK=FAILED. Verified backup: $BackupFile"
            throw
        }
    }
    throw $Failure
}
finally {
    if ($Lock) { $Lock.Dispose() }
    if ($HadNativeCommandPreference) {
        $PSNativeCommandUseErrorActionPreference = $PreviousNativeCommandPreference
    }
}
