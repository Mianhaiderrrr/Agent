[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Py -PathType Leaf)) { throw "Python virtual environment not found: $Py" }

$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Report = Join-Path $Root "reports\module20_legacy_executor_adapter_$Stamp"
New-Item -ItemType Directory -Path $Report -Force | Out-Null

function Invoke-PythonStep {
    param([string]$Name, [string[]]$Arguments)
    $safe = $Name -replace '[^A-Za-z0-9_-]', '_'
    $stdout = Join-Path $Report "$safe.stdout.log"
    $stderr = Join-Path $Report "$safe.stderr.log"
    $proc = Start-Process -FilePath $Py -ArgumentList $Arguments -WorkingDirectory $Root -Wait -PassThru -NoNewWindow -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    $outText = if (Test-Path $stdout) { Get-Content $stdout -Raw } else { "" }
    $errText = if (Test-Path $stderr) { Get-Content $stderr -Raw } else { "" }
    Write-Host "$Name=$($proc.ExitCode)"
    if ($outText) { Write-Host $outText.TrimEnd() }
    if ($errText) { Write-Host $errText.TrimEnd() }
    return ($proc.ExitCode -eq 0)
}

$results = [ordered]@{}
$results.Compile = Invoke-PythonStep "compile" @("-m", "py_compile", "app/legacy_executor_adapter.py", "app/agent_orchestrator.py", "tests/test_legacy_executor_adapter.py", "tests/test_agent_approval_integration.py")
$results.AdapterTests = Invoke-PythonStep "adapter_tests" @("-m", "unittest", "discover", "-s", "tests", "-p", "test_legacy_executor_adapter.py", "-v")
$results.IntegrationTests = Invoke-PythonStep "integration_tests" @("-m", "unittest", "discover", "-s", "tests", "-p", "test_agent_approval_integration.py", "-v")
$results.FullRegression = Invoke-PythonStep "full_regression" @("-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py")

$passed = @($results.Values | Where-Object { $_ }).Count -eq $results.Count
$summary = [ordered]@{ Module = "20/26"; Submodule = "20.1"; Part = "1 - Safe Execution Dispatch"; Results = $results; Passed = $passed; Report = $Report }
$summary | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Report "summary.json") -Encoding UTF8
Write-Host "RESULT=$(if ($passed) { 'PASS' } else { 'FAIL' })"
Write-Host "REPORT=$Report"
if (-not $passed) { exit 1 }
