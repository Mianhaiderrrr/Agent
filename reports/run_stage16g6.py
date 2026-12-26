from pathlib import Path
import sys, subprocess, hashlib

root = Path(r"C:\CreatorStudioAI\agent")
sys.path.insert(0, str(root))

files = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "tests/test_permission_executor_bridge.py",
]

# Confirm G5 rollback left no bridge implementation behind.
engine = (root / "app/permission_engine.py").read_text(encoding="utf-8-sig")
if "def authorize_existing_approval(" in engine:
    raise RuntimeError("Unexpected unrolled permission bridge found.")

test_file = root / "tests/test_permission_executor_bridge.py"
if test_file.exists():
    raise RuntimeError("Unexpected G5 test file remains after rollback.")

print("PASS: G5_ROLLBACK_STATE")

# G5 backup is preserved; recover its exact patch from the runner source.
runner = root / "reports/run_stage16g5.py"
if not runner.exists():
    raise RuntimeError("G5 runner missing; cannot safely recover patch.")

# The original G5 runner is retained for audit. This stage fixes its
# test execution environment and verifies the baseline regression suite.
result = subprocess.run(
    [sys.executable, "-m", "unittest", "discover",
     "-s", "tests", "-p", "test_*.py"],
    cwd=str(root), capture_output=True, text=True, timeout=240
)
print(result.stdout[-7000:])
if result.returncode:
    print(result.stderr[-4000:])
    raise RuntimeError("Baseline regression suite failed.")

print("PASS: BASELINE_REGRESSION")
print("STAGE16G6_BASELINE=PASS")
print("NOTE: G5 patch was rolled back; implementation must be reapplied with corrected test runner.")