# Creates and tests an isolated JARVIS development workspace.
# It deliberately never changes C:\CreatorStudioAI\agent.
[CmdletBinding()]
param(
    [string]$RepositoryUrl = "https://github.com/Mianhaiderrrr/Agent.git",
    [string]$Branch = "agent/autonomous-development-pipeline",
    [string]$WorkspaceRoot = (Join-Path $env:LOCALAPPDATA "CreatorStudioAI\dev-workspaces"),
    [string]$LiveRoot = "C:\CreatorStudioAI\agent"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

function Invoke-Checked {
    param([string]$FilePath, [string[]]$Arguments, [string]$Failure)
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Failure (exit code $LASTEXITCODE)"
    }
}

if ($RepositoryUrl -ne "https://github.com/Mianhaiderrrr/Agent.git") {
    throw "Repository URL is not on the allowlist."
}
if ($Branch -notmatch '^agent/[a-z0-9][a-z0-9._/-]{0,100}$' -or $Branch.Contains("..")) {
    throw "Branch name is invalid."
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "Git is required. Install Git for Windows, then rerun."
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
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Workspace = Join-Path $ResolvedWorkspaceRoot "agent-$Stamp"
if (Test-Path -LiteralPath $Workspace) {
    throw "Workspace path already exists; refusing to overwrite: $Workspace"
}

$CreatedByThisRun = $false
try {
    Write-Host "Creating isolated workspace: $Workspace"
    Invoke-Checked -FilePath "git" -Arguments @("clone", "--single-branch", "--branch", $Branch, $RepositoryUrl, $Workspace) -Failure "Git clone failed"
    $CreatedByThisRun = $true

    Push-Location $Workspace
    try {
        $Origin = (& git remote get-url origin).Trim()
        if ($LASTEXITCODE -ne 0 -or $Origin -ne $RepositoryUrl) {
            throw "Cloned workspace origin does not match the repository allowlist."
        }

        $CheckedOutBranch = (& git branch --show-current).Trim()
        if ($LASTEXITCODE -ne 0 -or $CheckedOutBranch -ne $Branch) {
            throw "Cloned workspace is not on the requested development branch."
        }

        $Head = (& git rev-parse HEAD).Trim()
        if ($LASTEXITCODE -ne 0 -or $Head -notmatch '^[0-9a-f]{40}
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
        & $VenvPython -m unittest discover -s tests -v 2>&1 | Tee-Object -FilePath $Log
        if ($LASTEXITCODE -ne 0) {
            throw "Regression suite failed. Review $Log"
        }

        Write-Host ""
        Write-Host "ISOLATED_WORKSPACE_TESTS=PASS"
        Write-Host "BRANCH=$Branch"
        Write-Host "COMMIT=$Head"
        Write-Host "WORKSPACE=$Workspace"
        Write-Host "TEST_LOG=$Log"
        Write-Host "LIVE_INSTALLATION=UNCHANGED"
        Write-Host "LIVE_ROOT=$ResolvedLiveRoot"
    } finally {
        Pop-Location
    }
} catch {
    Write-Error $_
    if ($CreatedByThisRun) {
        Write-Warning "The isolated workspace was retained for diagnosis. The live installation was not touched."
    }
    throw
}
) {
            throw "Could not verify the checked-out commit."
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
        & $VenvPython -m unittest discover -s tests -v 2>&1 | Tee-Object -FilePath $Log
        if ($LASTEXITCODE -ne 0) {
            throw "Regression suite failed. Review $Log"
        }

        Write-Host ""
        Write-Host "ISOLATED_WORKSPACE_TESTS=PASS"
        Write-Host "BRANCH=$Branch"
        Write-Host "COMMIT=$Head"
        Write-Host "WORKSPACE=$Workspace"
        Write-Host "TEST_LOG=$Log"
        Write-Host "LIVE_INSTALLATION=UNCHANGED"
        Write-Host "LIVE_ROOT=$ResolvedLiveRoot"
    } finally {
        Pop-Location
    }
} catch {
    Write-Error $_
    if ($CreatedByThisRun) {
        Write-Warning "The isolated workspace was retained for diagnosis. The live installation was not touched."
    }
    throw
}
