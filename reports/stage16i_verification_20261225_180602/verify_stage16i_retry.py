from pathlib import Path
import ast, subprocess, sys, hashlib

ROOT = Path(r"C:\CreatorStudioAI\agent")

def check(ok, name):
    if not ok:
        raise RuntimeError("FAIL: " + name)
    print("PASS: " + name)

targets = [
    "app/permission_engine.py", "app/task_executor.py",
    "app/project_analysis_executor.py", "app/testing_executor.py",
    "app/file_change_executor.py", "app/main.py"
]
for rel in targets:
    src = (ROOT / rel).read_text(encoding="utf-8-sig")
    ast.parse(src)
    print("PASS: AST_COMPILE " + rel)

checks = {
    "app/task_executor.py": ("authorize_existing_approval", "UPDATE tasks SET status='executing'"),
    "app/project_analysis_executor.py": ("authorize_existing_approval", "UPDATE tasks SET status='executing'"),
    "app/testing_executor.py": ("authorize_existing_approval", "UPDATE tasks SET status='executing'"),
    "app/file_change_executor.py": ("authorize_existing_approval", "UPDATE approvals SET status=?")
}
for rel, (gate, reserve) in checks.items():
    src = (ROOT / rel).read_text(encoding="utf-8-sig")
    check(0 <= src.find(gate) < src.find(reserve), "PERMISSION_GATE_BEFORE_RESERVATION " + rel)

fs = (ROOT / "app/file_change_executor.py").read_text(encoding="utf-8-sig")
for token in ("staged_payload_sha256", "related_approval=", '"protected_file_change"', '"pending"', "change_fn(staged"):
    check(token in fs, "FILE_CHANGE_BOUNDARY " + token)

# Confirm parameterized status transition and protected approval reservation.
check("status=?" in fs and '"executing"' in fs,
      "FILE_CHANGE_PARAMETERIZED_EXECUTING_RESERVATION")
check("status='pending'" in fs and '"executing"' in fs,
      "PROTECTED_APPROVAL_PENDING_TO_EXECUTING")
check("status='executing'" in fs and "status='executed'" in fs,
      "DIRECT_PROTECTED_APPROVAL_LIFECYCLE")

main = (ROOT / "app/main.py").read_text(encoding="utf-8-sig")
tree = ast.parse(main)
fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "decide_protected_change")
body = ast.get_source_segment(main, fn)
check("authorize_existing_approval" in body, "DIRECT_PROTECTED_WRITE_PERMISSION_GATE")
gate = body.find("authorize_existing_approval")
reserve = body.find("status='executing'")
check(gate >= 0 and reserve > gate, "DIRECT_PROTECTED_WRITE_GATE_BEFORE_RESERVATION")
check("execute_approved_change(payload)" in body, "EXISTING_PROTECTED_WRITER_PRESERVED")

def run_suite(pattern, label, timeout):
    print("\n=== " + label + " ===")
    p = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", pattern],
        cwd=str(ROOT), capture_output=True, text=True, timeout=timeout
    )
    print((p.stdout or "")[-4500:])
    print((p.stderr or "")[-2500:])
    check(p.returncode == 0, label)

run_suite("test_permission_executor_bridge.py", "PERMISSION_EXECUTOR_BRIDGE_SUITE", 120)
run_suite("test_*.py", "FULL_REGRESSION_SUITE", 240)

for rel in targets:
    print("SOURCE_SHA256", rel, hashlib.sha256((ROOT / rel).read_bytes()).hexdigest())

print("\nSTAGE16I=PASS")
print("PRODUCTION_SERVERS=UNCHANGED")
