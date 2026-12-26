[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Py -PathType Leaf)) { throw "Python venv not found: $Py" }

$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Report = Join-Path $Root "reports\module18_1_static_audit_$Stamp"
New-Item -ItemType Directory -Path $Report -Force | Out-Null
$AuditPy = Join-Path $Report "audit_module18.py"

$AuditSource = @'
import ast
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
source = (root / "app" / "agent_approval_bridge.py").read_text(encoding="utf-8-sig")
test_source = (root / "tests" / "test_agent_approval_bridge.py").read_text(encoding="utf-8-sig")
tree = ast.parse(source)
test_tree = ast.parse(test_source)
checks = []

def check(name, passed, detail=""):
    checks.append({"name": name, "passed": bool(passed), "detail": detail})

def find_class(module, name):
    return next((n for n in module.body if isinstance(n, ast.ClassDef) and n.name == name), None)

def find_method(cls, name):
    if cls is None:
        return None
    return next((n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name), None)

bridge = find_class(tree, "AgentApprovalBridge")
validate = find_method(bridge, "validate")
protected = find_method(bridge, "_validate_protected_change")

sql_calls = []
for node in ast.walk(tree):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "execute":
        first = node.args[0] if node.args else None
        sql = first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else None
        sql_calls.append(sql)
all_select = bool(sql_calls) and all(isinstance(sql, str) and sql.lstrip().upper().startswith("SELECT") for sql in sql_calls)
check("database_queries_are_select_only", all_select, f"execute_calls={len(sql_calls)}")

transaction_calls = []
for node in ast.walk(tree):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr.lower() in {"commit", "rollback", "executescript"}:
        transaction_calls.append(node.func.attr)
check("bridge_has_no_transaction_mutations", not transaction_calls, ",".join(transaction_calls))

validate_text = ast.unparse(validate) if validate else ""
protected_text = ast.unparse(protected) if protected else ""
check("validate_method_exists", validate is not None)
check("task_identity_is_bound", "task_id" in validate_text and "legacy_task_id" in validate_text and "!=" in validate_text)
check("approval_payload_category_is_checked", "payload.get('category')" in validate_text and "category" in validate_text)
check("legacy_plan_hash_is_checked", "plan_sha256" in validate_text and "sha256" in validate_text)
check("legacy_plan_category_is_checked", "plan.get('category')" in validate_text and "category" in validate_text)

required_tokens = ["protected_change_approval_id", "staged_payload_sha256", "protected_file_change", "pending", "sha256", "original_sha256", "content", "path"]
check("protected_change_validator_exists", protected is not None)
check("protected_change_binding_checks", all(token in protected_text for token in required_tokens),
      ",".join(token for token in required_tokens if token not in protected_text))

test_methods = {n.name for n in ast.walk(test_tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
required_tests = {
    "test_rejects_approval_payload_category_mismatch",
    "test_accepts_bound_file_change_approval",
    "test_rejects_file_change_payload_hash_mismatch",
    "test_rejects_non_pending_protected_approval",
}
missing = sorted(required_tests - test_methods)
check("required_protected_approval_tests_exist", not missing, ",".join(missing))

print(json.dumps({"checks": checks, "passed": sum(x["passed"] for x in checks), "failed": sum(not x["passed"] for x in checks)}, indent=2))
sys.exit(0 if all(x["passed"] for x in checks) else 1)
'@

[System.IO.File]::WriteAllText($AuditPy, $AuditSource, [System.Text.UTF8Encoding]::new($false))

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
$results.StaticAudit = Invoke-PythonStep "static_audit" @($AuditPy, $Root)
$results.Compile = Invoke-PythonStep "compile" @("-m", "py_compile", "app/agent_approval_bridge.py", "tests/test_agent_approval_bridge.py")
$results.FocusedTests = Invoke-PythonStep "focused_tests" @("-m", "unittest", "discover", "-s", "tests", "-p", "test_agent_approval_bridge.py", "-v")
$results.FullRegression = Invoke-PythonStep "full_regression" @("-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py")

$passed = @($results.Values | Where-Object { $_ }).Count -eq $results.Count
$summary = [ordered]@{ Module="18/26"; Submodule="18.1"; Part="3 - Static Security Audit"; Results=$results; Passed=$passed; Report=$Report }
$summary | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Report "summary.json") -Encoding UTF8
Write-Host "RESULT=$(if ($passed) { 'PASS' } else { 'FAIL' })"
Write-Host "REPORT=$Report"
if (-not $passed) { exit 1 }
