import ast, json, sys
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
source = (root / "app/main.py").read_text(encoding="utf-8-sig")
tree = ast.parse(source)

names = {
    "request_project_search_execution_approval",
    "request_project_analysis_execution_approval",
    "request_testing_execution_approval",
    "request_file_change_execution_approval",
    "execute_approved_project_search",
    "execute_approved_project_analysis",
    "execute_approved_tests",
    "execute_approved_file_change",
}
found = {}

for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
        found[node.name] = ast.get_source_segment(source, node)

missing = sorted(names - found.keys())
if missing:
    raise SystemExit("MISSING_ROUTE_FUNCTIONS=" + ",".join(missing))

report = Path(sys.argv[1])
(report / "route_contracts.txt").write_text(
    "\n\n".join(f"===== {name} =====\n{found[name]}" for name in sorted(found)),
    encoding="utf-8"
)

checks = {}
for category, name in {
    "project_search": "request_project_search_execution_approval",
    "project_analysis": "request_project_analysis_execution_approval",
    "testing": "request_testing_execution_approval",
    "file_change": "request_file_change_execution_approval",
}.items():
    body = found[name]
    checks[category] = {
        "writes_category_to_approval_payload": '"category"' in body or "'category'" in body,
        "writes_task_reference": "task_id" in body,
        "writes_plan_hash": "plan_sha256" in body,
    }

(report / "contract_checks.json").write_text(
    json.dumps(checks, indent=2), encoding="utf-8"
)

print("MODULE=44/44")
print("ROUTE_FUNCTIONS=" + str(len(found)))
print("CONTRACT_REPORT=" + str(report / "route_contracts.txt"))
print("CHECKS=" + json.dumps(checks, sort_keys=True))
print("PRODUCTION_FILES_MODIFIED=NO")
