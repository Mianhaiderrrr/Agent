[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Py -PathType Leaf)) { throw "Python virtual environment not found: $Py" }

$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Report = Join-Path $Root "reports\module26_final_readiness_$Stamp"
New-Item -ItemType Directory -Path $Report -Force | Out-Null

function Invoke-ReadinessStep {
    param([Parameter(Mandatory)][string]$Name, [Parameter(Mandatory)][string]$FileName, [Parameter(Mandatory)][string[]]$Arguments)
    $stdout = Join-Path $Report "$FileName.stdout.log"
    $stderr = Join-Path $Report "$FileName.stderr.log"
    $proc = Start-Process -FilePath $Py -ArgumentList $Arguments -WorkingDirectory $Root -Wait -PassThru -NoNewWindow -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    $outText = if (Test-Path -LiteralPath $stdout) { Get-Content -LiteralPath $stdout -Raw } else { "" }
    $errText = if (Test-Path -LiteralPath $stderr) { Get-Content -LiteralPath $stderr -Raw } else { "" }
    Write-Host "$Name=$($proc.ExitCode)"
    if ($outText) { Write-Host $outText.TrimEnd() }
    if ($errText) { Write-Host $errText.TrimEnd() }
    return ($proc.ExitCode -eq 0)
}

$results = [ordered]@{}
$configPath = Join-Path $Root "config\settings.json"
$startPath = Join-Path $Root "start.ps1"
$config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
$launcher = Get-Content -LiteralPath $startPath -Raw
$staticFailures = @()
if ($config.host -ne "127.0.0.1") { $staticFailures += "Runtime host is not loopback." }
if ([int]$config.port -ne 8765) { $staticFailures += "Unexpected runtime port." }
if ($config.llm_enabled -ne $false) { $staticFailures += "LLM must remain disabled in this phase." }
if ($config.project_root -ne "C:\CreatorStudioAI") { $staticFailures += "Unexpected project root." }
if ($launcher -notmatch '--host","127\.0\.0\.1"') { $staticFailures += "Launcher does not bind to loopback." }
if ($launcher -match '--host"\s*,\s*"0\.0\.0\.0"') { $staticFailures += "Launcher exposes a non-loopback bind." }
if ($staticFailures.Count -eq 0) { $results.StaticDeploymentContract = $true; Write-Host "static_deployment_contract=PASS" }
else { $results.StaticDeploymentContract = $false; Write-Host "static_deployment_contract=FAIL"; $staticFailures | ForEach-Object { Write-Host " - $_" } }

$results.DependencyHealth = Invoke-ReadinessStep "dependency_health" "dependency_health" @("-m", "pip", "check")
$results.CompileAll = Invoke-ReadinessStep "compile_all" "compile_all" @("-m", "compileall", "-q", "app", "tests")
$results.ReadinessTests = Invoke-ReadinessStep "readiness_tests" "readiness_tests" @("-m", "unittest", "discover", "-s", "tests", "-p", "test_final_readiness.py", "-v")
$results.FullRegression = Invoke-ReadinessStep "full_regression" "full_regression" @("-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py")

$trackedWarnings = @()
$git = Get-Command git -ErrorAction SilentlyContinue
if ($git) {
    $tracked = @(& git ls-files)
    foreach ($item in $tracked) {
        $isEnvFile = ($item -match '(^|/)\.env($|\.)') -and ($item -ne ".env.example")
        $isRuntimeArtifact = $item -match '(^|/)(secrets|reports|logs)/|\.sqlite(?:3)?(?:-|$)|\.db(?:-|$)'
        if ($isEnvFile -or $isRuntimeArtifact) { $trackedWarnings += $item }
    }
    $trackedBytecode = @($tracked | Where-Object { $_ -match '\.py[co]$|(^|/)__pycache__/' })
    if ($trackedBytecode.Count -gt 0) { Write-Host "WARNING_TRACKED_BYTECODE=$($trackedBytecode.Count)"; $trackedBytecode | ForEach-Object { Write-Host "TRACKED_BYTECODE=$_"} }
} else { Write-Host "WARNING_GIT_NOT_AVAILABLE=tracked artifact inventory skipped" }

if ($trackedWarnings.Count -gt 0) { $results.TrackedSensitiveArtifacts = $false; Write-Host "tracked_sensitive_artifacts=FAIL"; $trackedWarnings | ForEach-Object { Write-Host "TRACKED_SENSITIVE=$_"} }
else { $results.TrackedSensitiveArtifacts = $true; Write-Host "tracked_sensitive_artifacts=PASS" }

if ($git) { & git diff --check; $results.GitDiffCheck = ($LASTEXITCODE -eq 0); Write-Host "git_diff_check=$LASTEXITCODE" }
else { $results.GitDiffCheck = $true }

$passed = @($results.Values | Where-Object { $_ }).Count -eq $results.Count
$summary = [ordered]@{ Module = "26/26"; Submodule = "26.1"; Part = "1 - Final Production Readiness Audit"; Results = $results; Passed = $passed; TrackedSensitiveArtifacts = $trackedWarnings; Report = $Report }
$summary | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $Report "summary.json") -Encoding UTF8
Write-Host "RESULT=$(if ($passed) { 'PASS' } else { 'FAIL' })"
Write-Host "REPORT=$Report"
if (-not $passed) { exit 1 }
