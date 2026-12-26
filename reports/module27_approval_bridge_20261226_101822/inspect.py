import ast, json, pathlib, sys

root = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])
source = (root / "app" / "main.py").read_text(encoding="utf-8-sig")
tree = ast.parse(source)

names = {
    "validate_task_for_governance",
    "decide_task_governance_approval",
    "request_project_search_execution_approval",
    "decide_project_search_execution_approval",
    "request_project_analysis_execution_approval",
    "decide_project_analysis_execution_approval",
    "request_testing_execution_approval",
    "decide_testing_execution_approval",
    "request_file_change_execution_approval",
    "decide_file_change_execution_approval",
}

found = {}
for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
        found[node.name] = {
            "line": node.lineno,
            "source": ast.get_source_segment(source, node)
        }

(report / "approval_contracts.json").write_text(
    json.dumps(found, indent=2), encoding="utf-8"
)
print("APPROVAL_FUNCTIONS=" + str(len(found)))
print("MISSING=" + str(len(names - found.keys())))
print("CONTRACTS=" + str(report / "approval_contracts.json"))