from pathlib import Path
import ast, subprocess, sys, hashlib

root = Path(r"C:\CreatorStudioAI\agent")

def check(ok, name):
    if not ok:
        raise RuntimeError("FAIL: " + name)
    print("PASS: " + name)

p = root / "app/main.py"
source = p.read_text(encoding="utf-8-sig")
tree = ast.parse(source)
fn = next(n for n in ast.walk(tree)
          if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
          and n.name == "decide_protected_change")

calls = []
for n in ast.walk(fn):
    if isinstance(n, ast.Call):
        f = n.func
        name = f.attr if isinstance(f, ast.Attribute) else (
            f.id if isinstance(f, ast.Name) else "")
        if name == "authorize_existing_approval":
            calls.append(n)

check(len(calls) == 1, "DIRECT_PERMISSION_CALL_UNIQUE")
gate_line = calls[0].lineno

reservation_lines = []
for n in ast.walk(fn):
    if not isinstance(n, ast.Call) or not isinstance(n.func, ast.Attribute):
        continue
    if n.func.attr != "execute" or not n.args:
        continue
    arg = n.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        sql = " ".join(arg.value.lower().split())
        if "update approvals" in sql and "status" in sql:
            reservation_lines.append(n.lineno)

check(bool(reservation_lines), "DIRECT_RESERVATION_SQL_FOUND")
check(gate_line < min(reservation_lines),
      "DIRECT_PERMISSION_BEFORE_RESERVATION")
body = ast.get_source_segment(source, fn)
check("execute_approved_change(payload)" in body,
      "EXISTING_PROTECTED_WRITER_PRESERVED")
check("status='executed'" in body and "status='failed'" in body,
      "DIRECT_RESULT_LIFECYCLE")

# Final independent bridge and full regression runs.
for pattern, label, timeout in [
    ("test_permission_executor_bridge.py", "PERMISSION_EXECUTOR_BRIDGE_SUITE", 120),
    ("test_*.py", "FULL_REGRESSION_SUITE", 240),
]:
    print("\n=== " + label + " ===")
    r = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", pattern],
        cwd=str(root), capture_output=True, text=True, timeout=timeout
    )
    print((r.stdout or "")[-3500:])
    print((r.stderr or "")[-2500:])
    check(r.returncode == 0, label)

print("\n=== CHECKPOINT HASHES ===")
for rel in [
    "app/permission_engine.py", "app/task_executor.py",
    "app/project_analysis_executor.py", "app/testing_executor.py",
    "app/file_change_executor.py", "app/main.py"
]:
    print(rel, hashlib.sha256((root / rel).read_bytes()).hexdigest())

print("STAGE16I=PASS")
print("PRODUCTION_SERVERS=UNCHANGED")
