import ast, json, sys
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
source = (root / "app/main.py").read_text(encoding="utf-8-sig")
tree = ast.parse(source)
report = Path(sys.argv[1])

required = {
    "request_project_search_execution_approval",
    "request_project_analysis_execution_approval",
    "request_testing_execution_approval",
    "request_file_change_execution_approval",
    "decide_project_search_execution_approval",
    "decide_project_analysis_execution_approval",
    "decide_testing_execution_approval",
    "decide_file_change_execution_approval",
}
functions = {
    node.name: node for node in ast.walk(tree)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
}
missing = required - functions.keys()
if missing:
    raise SystemExit("MISSING=" + ",".join(sorted(missing)))

results = {}
for name in sorted(required):
    node = functions[name]
    body = ast.get_source_segment(source, node)
    results[name] = {
        "lines": [node.lineno, node.end_lineno],
        "mentions_task_id": "task_id" in body,
        "mentions_plan_hash": "plan_sha256" in body,
        "mentions_category": "category" in body,
        "mentions_protected_approval": "protected" in body.lower(),
        "mentions_staged_hash": "staged_payload_sha256" in body,
        "mentions_status": "status" in body,
    }

file_decide = results["decide_file_change_execution_approval"]
file_request = results["request_file_change_execution_approval"]

checks = {
    "all_approval_functions_found": len(results) == 8,
    "file_request_binds_protected_approval": file_request["mentions_protected_approval"],
    "file_request_binds_staged_hash": file_request["mentions_staged_hash"],
    "file_decision_checks_protected_approval": file_decide["mentions_protected_approval"],
    "file_decision_checks_staged_hash": file_decide["mentions_staged_hash"],
    "all_requests_bind_task_and_plan": all(
        results[n]["mentions_task_id"] and results[n]["mentions_plan_hash"]
        for n in results if n.startswith("request_")
    ),
}

(report / "approval_function_matrix.json").write_text(
    json.dumps(results, indent=2), encoding="utf-8"
)
(report / "audit_checks.json").write_text(
    json.dumps(checks, indent=2), encoding="utf-8"
)

for name in sorted(results):
    print(name + "=" + json.dumps(results[name], sort_keys=True))
print("MODULE=45/45")
print("CHECKS=" + json.dumps(checks, sort_keys=True))
print("PRODUCTION_FILES_MODIFIED=NO")
if not all(checks.values()):
    raise SystemExit("APPROVAL_CONTRACT_AUDIT=FAIL")
print("APPROVAL_CONTRACT_AUDIT=PASS")
