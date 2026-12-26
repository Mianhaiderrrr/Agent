from pathlib import Path
import ast
import hashlib
import subprocess
import sys

p = Path(sys.argv[1])
source = p.read_text(encoding="utf-8")

if "def _run_trusted_regressions(" in source:
    raise SystemExit("Stage 2 already appears installed. No changes made.")

if "def _target(relative_path: str, protection_manager=manager)" not in source:
    raise SystemExit("Unexpected source version. No changes made.")

source = source.replace(
    "import hashlib\nimport threading\nimport time\n",
    "import hashlib\nimport subprocess\nimport sys\nimport threading\nimport time\n",
    1,
)

guard = '''    if relative.lower() == "tests" or relative.lower().startswith("tests/"):
        raise ProtectedChangeError(
            "Protected changes to the tests directory are not allowed."
        )

'''
anchor = "    return target, target.relative_to(root).as_posix()\n"
if anchor not in source:
    raise SystemExit("Target guard insertion point missing.")

source = source.replace(anchor, guard + anchor, 1)

helper = '''

_REGRESSION_POLICY = {
    "app/critical_protection.py": (
        "tests.test_critical_protection",
        "tests.test_protected_change_recovery",
        "tests.test_protected_change_service",
    ),
    "app/protected_change_service.py": (
        "tests.test_critical_protection",
        "tests.test_protected_change_recovery",
        "tests.test_protected_change_service",
    ),
    "app/main.py": (
        "tests.test_critical_protection",
        "tests.test_protected_change_recovery",
        "tests.test_protected_change_service",
    ),
}

_REGRESSION_TIMEOUT_SECONDS = 120


def _run_trusted_regressions(relative_path: str, project_root: Path) -> dict:
    modules = _REGRESSION_POLICY.get(relative_path)

    if modules is None:
        return {
            "required": False,
            "passed": True,
            "modules": [],
        }

    try:
        result = subprocess.run(
            [sys.executable, "-m", "unittest", *modules],
            cwd=str(project_root),
            capture_output=True,
            text=True,
            timeout=_REGRESSION_TIMEOUT_SECONDS,
            check=False,
        )

        output = (result.stdout or "") + (result.stderr or "")

        return {
            "required": True,
            "passed": result.returncode == 0,
            "modules": list(modules),
            "returncode": result.returncode,
            "output_tail": output[-12000:],
        }

    except subprocess.TimeoutExpired as exc:
        return {
            "required": True,
            "passed": False,
            "modules": list(modules),
            "timed_out": True,
            "output_tail": str(exc.stdout or "")[-12000:],
        }

    except Exception as exc:
        return {
            "required": True,
            "passed": False,
            "modules": list(modules),
            "error": f"{type(exc).__name__}: {exc}",
        }

'''
anchor = "\ndef execute_approved_change(payload: dict, protection_manager=manager) -> dict:\n"

if anchor not in source:
    raise SystemExit("Execution function insertion point missing.")

source = source.replace(anchor, helper + anchor, 1)

anchor = '''            new_hash = hashlib.sha256(saved).hexdigest()

            audit_error = _audit(protection_manager, {
'''
replacement = '''            new_hash = hashlib.sha256(saved).hexdigest()

            regression = _run_trusted_regressions(
                relative,
                Path(protection_manager.root).resolve(),
            )

            if not regression["passed"]:
                raise RuntimeError(
                    "Trusted regression tests failed or timed out. "
                    + str(regression.get("output_tail", regression.get("error", "")))[-3000:]
                )

            audit_error = _audit(protection_manager, {
'''

if anchor not in source:
    raise SystemExit("Regression insertion point missing.")

source = source.replace(anchor, replacement, 1)

source = source.replace(
    '                "python_compile": True,\n            })',
    '                "python_compile": True,\n                "regression": regression,\n            })',
    1,
)

source = source.replace(
    '                    "audit_recorded": True,\n                },',
    '                    "audit_recorded": True,\n                    "regression": regression,\n                },',
    1,
)

ast.parse(source)
p.write_text(source, encoding="utf-8", newline="\n")

print("PATCH_SYNTAX=PASS")
print("PATCH_SHA256=" + hashlib.sha256(p.read_bytes()).hexdigest())
