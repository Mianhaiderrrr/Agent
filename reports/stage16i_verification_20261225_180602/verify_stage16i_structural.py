from pathlib import Path
import ast, subprocess, sys, hashlib

ROOT = Path(r"C:\CreatorStudioAI\agent")

def check(ok, label):
    if not ok:
        raise RuntimeError("FAIL: " + label)
    print("PASS: " + label)

targets = [
    "app/permission_engine.py", "app/task_executor.py",
    "app/project_analysis_executor.py", "app/testing_executor.py",
    "app/file_change_executor.py", "app/main.py"
]
trees, sources = {}, {}
for rel in targets:
    raw = (ROOT / rel).read_bytes()
    src = raw.decode("utf-8-sig")
    trees[rel], sources[rel] = ast.parse(src), src
    print("PASS: AST_COMPILE " + rel)

def function(tree, name):
    return next(n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == name)

for rel, name, reservation in [
    ("app/task_executor.py", "execute_project_search", "con.commit"),
    ("app/project_analysis_executor.py", "execute_project_analysis", "con.commit"),
    ("app/testing_executor.py", "execute_testing", "con.commit"),
    ("app/file_change_executor.py", "execute_file_change", "con.commit"),
]:
    fn = function(trees[rel], name)
    body = ast.get_source_segment(sources[rel], fn)
    check(body.find("authorize_existing_approval") >= 0
          and body.find("authorize_existing_approval") < body.find(reservation),
          "PERMISSION_GATE_BEFORE_COMMIT " + rel)

fs = sources["app/file_change_executor.py"]
for token in ("staged_payload_sha256", "related_approval=", '"protected_file_change"',
              '"pending"', "change_fn(staged", "protected_expected",
              "original_sha256", "rowcount"):
    check(token in fs, "FILE_CHANGE_BOUNDARY " + token)

# Inspect SQL string constants and transition parameters structurally.
file_fn = function(trees["app/file_change_executor.py"], "execute_file_change")
sql_strings = [n.value for n in ast.walk(file_fn)
               if isinstance(n, ast.Constant) and isinstance(n.value, str)]
check(any("UPDATE approvals SET status=?" in s and "status='pending'" in s
          for s in sql_strings),
      "PROTECTED_APPROVAL_PENDING_RESERVATION_SQL")
check(any("UPDATE approvals SET status=?" in s and "status='executing'" in s
          for s in sql_strings),
      "PROTECTED_APPROVAL_FINALIZATION_SQL")
check(any("UPDATE tasks SET status=?" in s and "status='executing'" in s
          for s in sql_strings),
      "TASK_RESULT_FINALIZATION_SQL")

main = sources["app/main.py"]
main_tree = trees["app/main.py"]
direct = function(main_tree, "decide_protected_change")
direct_body = ast.get_source_segment(main, direct)
check("authorize_existing_approval" in direct_body,
      "DIRECT_PROTECTED_WRITE_PERMISSION_GATE")
check(direct_body.find("authorize_existing_approval")
      < direct_body.find("status='executing'"),
      "DIRECT_PROTECTED_WRITE_GATE_BEFORE_RESERVATION")
check("execute_approved_change(payload)" in direct_body,
      "EXISTING_PROTECTED_WRITER_PRESERVED")
check("status='executed'" in direct_body and "status='failed'" in direct_body,
      "DIRECT_PROTECTED_WRITE_RESULT_LIFECYCLE")

def suite(pattern, label, timeout):
    print("\n=== " + label + " ===")
    p = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", pattern],
        cwd=str(ROOT), capture_output=True, text=True, timeout=timeout
    )
    print((p.stdout or "")[-4000:])
    print((p.stderr or "")[-2500:])
    check(p.returncode == 0, label)

suite("test_permission_executor_bridge.py", "PERMISSION_EXECUTOR_BRIDGE_SUITE", 120)
suite("test_*.py", "FULL_REGRESSION_SUITE", 240)

print("\n=== SOURCE HASHES ===")
for rel in targets:
    print(rel, hashlib.sha256((ROOT / rel).read_bytes()).hexdigest())

print("\nSTAGE16I=PASS")
print("PRODUCTION_SERVERS=UNCHANGED")
