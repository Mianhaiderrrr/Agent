from pathlib import Path
import ast, subprocess, sys, hashlib

root = Path(r"C:\CreatorStudioAI\agent")

def check(ok, name):
    if not ok:
        raise RuntimeError("FAIL: " + name)
    print("PASS:", name)

p = root / "app/main.py"
source = p.read_text(encoding="utf-8-sig")
tree = ast.parse(source)
fn = next(n for n in ast.walk(tree)
          if isinstance(n, ast.FunctionDef)
          and n.name == "decide_protected_change")
body = ast.get_source_segment(source, fn)
lines = body.splitlines()

gate = [i for i, s in enumerate(lines) if "authorize_existing_approval(" in s]
reservation = [
    i for i, s in enumerate(lines)
    if "UPDATE approvals SET status=?, note=? WHERE id=?" in s
    and "status='pending'" in s
]
check(len(gate) == 1, "DIRECT_PERMISSION_CALL_UNIQUE")
check(bool(reservation), "PENDING_RESERVATION_FOUND")
check(any(i > gate[0] for i in reservation),
      "APPROVAL_RESERVATION_AFTER_PERMISSION_CALL")
check("execute_approved_change(payload)" in body,
      "EXISTING_PROTECTED_WRITER_PRESERVED")

# Verify parameterized lifecycle values from actual AST call arguments.
lifecycle = []
for node in ast.walk(fn):
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        continue
    if node.func.attr != "execute" or len(node.args) < 2:
        continue
    sql, params = node.args[0], node.args[1]
    if (isinstance(sql, ast.Constant) and isinstance(sql.value, str)
            and "UPDATE approvals SET status=?" in sql.value
            and isinstance(params, (ast.Tuple, ast.List))
            and params.elts and isinstance(params.elts[0], ast.Constant)):
        lifecycle.append(params.elts[0].value)

check("failed" in lifecycle and "executed" in lifecycle,
      "DIRECT_RESULT_LIFECYCLE")

for rel in [
    "app/permission_engine.py", "app/task_executor.py",
    "app/project_analysis_executor.py", "app/testing_executor.py",
    "app/file_change_executor.py", "app/main.py"
]:
    ast.parse((root / rel).read_text(encoding="utf-8-sig"))
    print("PASS: AST_COMPILE", rel)

for pattern, label, timeout in [
    ("test_permission_executor_bridge.py", "BRIDGE_TESTS", 120),
    ("test_*.py", "FULL_REGRESSION", 240)
]:
    print("\n=== " + label + " ===")
    r = subprocess.run(
        [sys.executable, "-m", "unittest", "discover",
         "-s", "tests", "-p", pattern],
        cwd=str(root), capture_output=True, text=True, timeout=timeout
    )
    print(r.stdout[-3000:])
    print(r.stderr[-2000:])
    check(r.returncode == 0, label)

print("\n=== SOURCE HASHES ===")
for rel in [
    "app/permission_engine.py", "app/task_executor.py",
    "app/project_analysis_executor.py", "app/testing_executor.py",
    "app/file_change_executor.py", "app/main.py"
]:
    print(hashlib.sha256((root / rel).read_bytes()).hexdigest(), rel)

print("STAGE16I_STATIC_AND_REGRESSION=PASS")
print("PRODUCTION_SERVERS=UNCHANGED")
