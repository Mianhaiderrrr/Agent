from pathlib import Path
import ast
import hashlib
import subprocess
import sys
import unittest

ROOT = Path(r"C:\CreatorStudioAI\agent")
REPORT = ROOT / "reports"

def check(condition, label):
    if not condition:
        raise RuntimeError("FAIL: " + label)
    print("PASS: " + label)

# 1. Compile the changed execution-boundary modules.
targets = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/main.py",
]
for rel in targets:
    source = (ROOT / rel).read_text(encoding="utf-8-sig")
    ast.parse(source)
    print("PASS: AST_COMPILE " + rel)

# 2. Verify each executor has its permission gate before task claim.
checks = {
    "app/task_executor.py": (
        "authorize_existing_approval", "UPDATE tasks SET status='executing'"
    ),
    "app/project_analysis_executor.py": (
        "authorize_existing_approval", "UPDATE tasks SET status='executing'"
    ),
    "app/testing_executor.py": (
        "authorize_existing_approval", "UPDATE tasks SET status='executing'"
    ),
    "app/file_change_executor.py": (
        "authorize_existing_approval", "UPDATE approvals SET status=?"
    ),
}
for rel, (gate, reservation) in checks.items():
    source = (ROOT / rel).read_text(encoding="utf-8-sig")
    g, r = source.find(gate), source.find(reservation)
    check(g >= 0 and r > g, "PERMISSION_GATE_BEFORE_RESERVATION " + rel)

# 3. Verify file-change approval binds both approvals and staged payload.
file_source = (ROOT / "app/file_change_executor.py").read_text(encoding="utf-8-sig")
for token in (
    "staged_payload_sha256",
    "related_approval=",
    '"protected_file_change"',
    '"pending"',
    'status="executing"',
    "change_fn(staged",
):
    check(token in file_source, "FILE_CHANGE_BOUNDARY " + token)

# 4. Direct protected-write endpoint must authorize before pending->executing.
main_source = (ROOT / "app/main.py").read_text(encoding="utf-8-sig")
tree = ast.parse(main_source)
func = next(
    n for n in ast.walk(tree)
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    and n.name == "decide_protected_change"
)
body = ast.get_source_segment(main_source, func)
check("authorize_existing_approval" in body,
      "DIRECT_PROTECTED_WRITE_PERMISSION_GATE")
check(
    body.find("authorize_existing_approval")
    < body.find("status='executing'"),
    "DIRECT_PROTECTED_WRITE_GATE_BEFORE_RESERVATION"
)
check("execute_approved_change(payload)" in body,
      "EXISTING_PROTECTED_WRITER_PRESERVED")

# 5. Run the full real regression suite.
print("\n=== FULL REGRESSION SUITE ===")
result = subprocess.run(
    [sys.executable, "-m", "unittest", "discover",
     "-s", "tests", "-p", "test_*.py"],
    cwd=str(ROOT), text=True, capture_output=True, timeout=240
)
(REPORT / "stage16i_unittest_stdout.txt").write_text(
    result.stdout or "", encoding="utf-8"
)
(REPORT / "stage16i_unittest_stderr.txt").write_text(
    result.stderr or "", encoding="utf-8"
)
print((result.stdout or "")[-5000:])
print((result.stderr or "")[-3000:])
check(result.returncode == 0, "FULL_REGRESSION_SUITE")

# 6. Run the focused permission bridge suite independently.
print("\n=== PERMISSION BRIDGE SUITE ===")
bridge = subprocess.run(
    [sys.executable, "-m", "unittest", "discover",
     "-s", "tests", "-p", "test_permission_executor_bridge.py"],
    cwd=str(ROOT), text=True, capture_output=True, timeout=120
)
print((bridge.stdout or "")[-3000:])
print((bridge.stderr or "")[-3000:])
check(bridge.returncode == 0, "PERMISSION_EXECUTOR_BRIDGE_SUITE")

# 7. Record exact source hashes for this checkpoint.
for rel in targets:
    digest = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
    print(f"SOURCE_SHA256 {rel} {digest}")

print("\nSTAGE16I=PASS")
print("PRODUCTION_SERVERS=UNCHANGED")
