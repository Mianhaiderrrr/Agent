$ErrorActionPreference = 'Stop'
$Root = 'C:\CreatorStudioAI\agent'
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Target = Join-Path $Root 'app\protected_change_service.py'
$Stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$BackupDir = Join-Path $Root "reports\v240_stage2_$Stamp"

if (!(Test-Path $Python)) { throw "Python venv not found: $Python" }
if (!(Test-Path $Target)) { throw "Protected change service not found: $Target" }
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
Copy-Item -LiteralPath $Target -Destination (Join-Path $BackupDir 'protected_change_service.py.bak')
$OriginalHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Target).Hash

$Patcher = @'
from pathlib import Path
import sys

root = Path(r"C:\CreatorStudioAI\agent")
target = root / "app" / "protected_change_service.py"
s = target.read_text(encoding="utf-8")
if "TRUSTED_REGRESSION_POLICIES" in s:
    print("Stage 2 already appears to be installed; no patch applied.")
    raise SystemExit(0)

replacements = []
old = "import hashlib\nimport threading\nimport time\nfrom pathlib import Path\n"
new = "import hashlib\nimport subprocess\nimport sys\nimport threading\nimport time\nfrom pathlib import Path\n"
replacements.append((old, new, "imports"))

old = "MAX_CONTENT_BYTES = 300 * 1024\n\n_LOCKS_GUARD = threading.Lock()"
new = '''MAX_CONTENT_BYTES = 300 * 1024
REGRESSION_TIMEOUT_SECONDS = 180
TRUSTED_REGRESSION_POLICIES = {
    "app/critical_protection.py": "full",
    "app/protected_change_service.py": "full",
    "app/main.py": "full",
}


def _run_regression_policy(relative_path: str, root: Path) -> dict:
    if relative_path not in TRUSTED_REGRESSION_POLICIES:
        return {"status": "not_required", "returncode": 0, "output": ""}

    command = [
        sys.executable, "-m", "unittest", "discover",
        "-s", "tests", "-p", "test_*.py", "-v",
    ]
    try:
        completed = subprocess.run(
            command, cwd=str(root), capture_output=True, text=True,
            timeout=REGRESSION_TIMEOUT_SECONDS, check=False,
        )
        output = ((completed.stdout or "") + "\\n" + (completed.stderr or ""))[-12000:]
        return {
            "status": "passed" if completed.returncode == 0 else "failed",
            "returncode": completed.returncode,
            "output": output,
            "command": command,
        }
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ""
        err = exc.stderr or ""
        if isinstance(out, bytes): out = out.decode("utf-8", "replace")
        if isinstance(err, bytes): err = err.decode("utf-8", "replace")
        return {
            "status": "timeout", "returncode": None,
            "output": (str(out) + "\\n" + str(err))[-12000:],
            "command": command,
        }


_LOCKS_GUARD = threading.Lock()'''
replacements.append((old, new, "policy helpers"))

old = '''    if not target.is_file():
        raise ProtectedChangeError("Target must be an existing file.")

    if target.suffix.lower() != ".py":'''
new = '''    if not target.is_file():
        raise ProtectedChangeError("Target must be an existing file.")

    if relative_path.replace("\\\\", "/").lower().startswith("tests/"):
        raise ProtectedChangeError("The protected-change service cannot modify trusted test files.")

    if target.suffix.lower() != ".py":'''
replacements.append((old, new, "test directory protection"))

old = '''            saved_text = saved.decode("utf-8")
            compile(saved_text, str(target), "exec")

            new_hash = hashlib.sha256(saved).hexdigest()

            audit_error = _audit(protection_manager, {
                "event": "protected_change_validation_success",'''
new = '''            saved_text = saved.decode("utf-8")
            compile(saved_text, str(target), "exec")

            regression = _run_regression_policy(relative, Path(protection_manager.root))
            if regression["status"] in ("failed", "timeout"):
                raise RuntimeError(
                    "Trusted regression policy did not pass: "
                    + regression["status"] + ". " + regression.get("output", "")[-3000:]
                )

            new_hash = hashlib.sha256(saved).hexdigest()

            audit_error = _audit(protection_manager, {
                "event": "protected_change_validation_success",'''
replacements.append((old, new, "regression execution"))

old = '''                "byte_match": True,
                "python_compile": True,
            })'''
new = '''                "byte_match": True,
                "python_compile": True,
                "regression": regression,
            })'''
replacements.append((old, new, "success audit details"))

old = '''                "validation": {
                    "byte_match": True,
                    "python_compile": True,
                    "audit_recorded": True,
                },'''
new = '''                "validation": {
                    "byte_match": True,
                    "python_compile": True,
                    "audit_recorded": True,
                    "regression": regression,
                },'''
replacements.append((old, new, "success response details"))

for old, new, label in replacements:
    count = s.count(old)
    if count != 1:
        raise RuntimeError(f"Safe patch stopped: expected one anchor for {label}, found {count}.")
    s = s.replace(old, new, 1)

compile(s, str(target), "exec")
target.write_text(s, encoding="utf-8", newline="\n")
print("PATCH_APPLIED")
'@

try {
    $PatcherPath = Join-Path $BackupDir 'apply_stage2.py'
    Set-Content -LiteralPath $PatcherPath -Value $Patcher -Encoding UTF8
    Push-Location $Root
    & $Python $PatcherPath
    if ($LASTEXITCODE -ne 0) { throw 'Patch application failed.' }

    & $Python -m py_compile (Join-Path $Root 'app\protected_change_service.py')
    if ($LASTEXITCODE -ne 0) { throw 'Python compilation failed.' }

    & $Python -m unittest discover -s tests -p 'test_*.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'Trusted regression suite failed.' }

    $Probe = @'
import hashlib, tempfile
from pathlib import Path
from unittest.mock import patch
from app.critical_protection import ProtectionManager
from app.protected_change_service import execute_approved_change, ProtectedChangeError

with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    (root / "app").mkdir()
    target = root / "app" / "protected_change_service.py"
    original = b"VALUE = 1\n"
    target.write_bytes(original)
    manager = ProtectionManager(root=root)
    payload = {
        "path": "app/protected_change_service.py",
        "content": "VALUE = 2\n",
        "original_sha256": hashlib.sha256(original).hexdigest(),
    }
    forced = {"status": "failed", "returncode": 1, "output": "injected regression failure"}
    try:
        with patch("app.protected_change_service._run_regression_policy", return_value=forced):
            execute_approved_change(payload, protection_manager=manager)
    except ProtectedChangeError:
        pass
    else:
        raise AssertionError("Injected failing regression was not rejected")
    actual = target.read_bytes()
    if actual != original:
        raise AssertionError("Rollback did not restore exact original bytes")
print("FORCED_REGRESSION_ROLLBACK_PASS")
'@
    $ProbePath = Join-Path $BackupDir 'verify_rollback.py'
    Set-Content -LiteralPath $ProbePath -Value $Probe -Encoding UTF8
    & $Python $ProbePath
    if ($LASTEXITCODE -ne 0) { throw 'Forced regression rollback verification failed.' }

    $FinalHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Target).Hash
    $Report = [ordered]@{
        status = 'PASS'
        timestamp = (Get-Date).ToString('o')
        original_sha256 = $OriginalHash
        final_sha256 = $FinalHash
        backup = (Join-Path $BackupDir 'protected_change_service.py.bak')
        compile = 'PASS'
        trusted_tests = 'PASS'
        forced_regression_rollback = 'PASS'
    }
    $Report | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $BackupDir 'stage2_report.json') -Encoding UTF8
    Write-Host "V2.4 STAGE 2 VERIFIED. Report: $BackupDir" -ForegroundColor Green
}
catch {
    Write-Host "STAGE 2 FAILED: $($_.Exception.Message)" -ForegroundColor Red
    if (Test-Path (Join-Path $BackupDir 'protected_change_service.py.bak')) {
        Copy-Item -LiteralPath (Join-Path $BackupDir 'protected_change_service.py.bak') -Destination $Target -Force
        $RestoredHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Target).Hash
        if ($RestoredHash -ne $OriginalHash) { throw 'CRITICAL: rollback hash mismatch.' }
        Write-Host 'Original service restored and SHA256 verified.' -ForegroundColor Yellow
    }
    throw
}
finally {
    if ((Get-Location).Path -eq $Root) { Pop-Location }
}
