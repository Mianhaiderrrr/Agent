import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
bridge = root / "app" / "agent_approval_bridge.py"
tests = root / "tests" / "test_agent_approval_bridge.py"
report = Path(sys.argv[1])

checks = {}

def check(name, condition):
    checks[name] = bool(condition)
    if not condition:
        raise AssertionError("FAILED: " + name)

bridge_bytes = bridge.read_bytes()
test_bytes = tests.read_bytes()
source = bridge_bytes.decode("utf-8-sig")
test_source = test_bytes.decode("utf-8-sig")

tree = ast.parse(source)
test_tree = ast.parse(test_source)

check("bridge_sha256", hashlib.sha256(bridge_bytes).hexdigest() ==
      "7d1da66d893ae390488bcd91027ec4aa26385b4e049c89180e95928893ff57e0")
check("test_sha256", hashlib.sha256(test_bytes).hexdigest() ==
      "74469ae2bd56ce67dd88d48f920627abbfff92b96e622c8469361451fc738bdc")

bridge_class = next(
    n for n in tree.body
    if isinstance(n, ast.ClassDef) and n.name == "AgentApprovalBridge"
)
methods = {
    n.name: n for n in bridge_class.body
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
}
check("validate_method_present", "validate" in methods)
check("protected_validator_present", "_validate_protected_change" in methods)

sql_literals = []
for node in ast.walk(tree):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "execute" and node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                sql_literals.append(arg.value.strip().lower())

check("bridge_sql_is_read_only", bool(sql_literals) and all(
    statement.startswith("select") for statement in sql_literals
))
check("no_database_mutation_calls", not any(
    isinstance(n, ast.Attribute)
    and n.attr.lower() in {"commit", "rollback", "insert", "update", "delete"}
    for n in ast.walk(tree)
))

check("execution_action_status_binding", all(
    value in source for value in (
        "project_search_execution_authorization",
        "project_analysis_execution_authorization",
        "testing_execution_authorization",
        "file_change_execution_authorization",
        "approved_for_file_change_execution",
    )
))
check("task_identity_binding", 'payload.get("task_id")' in source)
check("plan_hash_binding", 'payload.get("plan_sha256")' in source)
check("plan_category_binding", 'plan.get("category") != category' in source)
check("approval_payload_category_binding",
      'payload.get("category") != category' in source)
check("protected_approval_identity_binding",
      'execution_payload.get("protected_change_approval_id")' in source)
check("protected_payload_sha256_binding",
      'execution_payload.get("staged_payload_sha256")' in source)
check("protected_action_and_pending_status",
      '"protected_file_change"' in source and '"pending"' in source)
check("protected_payload_content_validation", all(
    item in source for item in (
        '"path"', '"content"', '"original_sha256"'
    )
))
check("protected_hash_format_validation",
      r"[0-9a-fA-F]{64}" in source)
check("protected_validation_only_for_file_change",
      'if category == "file_change":' in source)

test_class = next(
    n for n in test_tree.body
    if isinstance(n, ast.ClassDef) and n.name == "ApprovalBridgeTests"
)
test_methods = {
    n.name for n in test_class.body
    if isinstance(n, ast.FunctionDef)
}
required_tests = {
    "test_valid_approval",
    "test_rejects_self_approval",
    "test_rejects_wrong_approval_id",
    "test_rejects_wrong_task_reference",
    "test_rejects_wrong_category",
    "test_rejects_plan_category_mismatch",
    "test_rejects_wrong_approval_status",
    "test_rejects_plan_hash_mismatch",
    "test_rejects_unapproved_task",
    "test_rejects_unknown_category",
    "test_rejects_approval_payload_category_mismatch",
    "test_accepts_bound_file_change_approval",
    "test_rejects_file_change_payload_hash_mismatch",
    "test_rejects_non_pending_protected_approval",
}
check("required_security_tests_present", required_tests.issubset(test_methods))

compile_result = subprocess.run(
    [sys.executable, "-m", "py_compile", str(bridge), str(tests)],
    cwd=root, capture_output=True, text=True
)
check("python_compile", compile_result.returncode == 0)

focused = subprocess.run(
    [sys.executable, "-m", "unittest", "tests/test_agent_approval_bridge.py"],
    cwd=root, capture_output=True, text=True
)
(report / "focused_tests.log").write_text(
    focused.stdout + "\n" + focused.stderr, encoding="utf-8"
)
check("focused_tests", focused.returncode == 0)

full = subprocess.run(
    [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
    cwd=root, capture_output=True, text=True
)
(report / "full_regression.log").write_text(
    full.stdout + "\n" + full.stderr, encoding="utf-8"
)
check("full_regression", full.returncode == 0)

summary = {
    "RESULT": "PASS",
    "MODULE": "18/26",
    "SUBMODULE": "18.1",
    "PART": 3,
    "CHECKS": checks,
    "CHECK_COUNT": len(checks),
    "BRIDGE_SHA256": hashlib.sha256(bridge_bytes).hexdigest(),
    "TEST_SHA256": hashlib.sha256(test_bytes).hexdigest(),
    "PRODUCTION_FILES_MODIFIED": False,
}
(report / "audit.json").write_text(
    json.dumps(summary, indent=2), encoding="utf-8"
)
print("RESULT=PASS")
print("MODULE=18/26")
print("SUBMODULE=18.1")
print("PART=3")
print(f"CHECKS_PASSED={len(checks)}")
print("FOCUSED_TESTS=PASS")
print("FULL_REGRESSION=PASS")
print("PRODUCTION_FILES_MODIFIED=NO")
print(f"REPORT={report}")
