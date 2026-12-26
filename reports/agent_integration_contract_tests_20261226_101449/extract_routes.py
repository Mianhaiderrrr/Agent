import ast, json, pathlib, sys

root = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])
src = (root / "app" / "main.py").read_text(encoding="utf-8-sig")
tree = ast.parse(src)

routes = {}
for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        decorators = [ast.get_source_segment(src, d) or "" for d in node.decorator_list]
        if any("app." in d for d in decorators):
            routes[node.name] = {
                "line": node.lineno,
                "decorators": decorators,
                "args": [a.arg for a in node.args.args],
                "source": ast.get_source_segment(src, node)
            }

required = [
    "startup", "get_auth_status", "get_tasks", "get_approvals", "get_events",
    "validate_task_for_governance", "decide_task_governance_approval",
    "request_project_search_execution_approval",
    "decide_project_search_execution_approval", "execute_approved_project_search",
    "request_project_analysis_execution_approval",
    "decide_project_analysis_execution_approval", "execute_approved_project_analysis",
    "request_testing_execution_approval", "decide_testing_execution_approval",
    "execute_approved_tests", "request_file_change_execution_approval",
    "decide_file_change_execution_approval", "execute_approved_file_change"
]

out = {
    "routes": {k: routes[k] for k in required if k in routes},
    "missing": [k for k in required if k not in routes]
}
(report / "route_contracts.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print("ROUTE_CONTRACTS=" + str(report / "route_contracts.json"))
print("ROUTES_FOUND=" + str(len(out["routes"])))
print("MISSING_ROUTES=" + str(len(out["missing"])))
if out["missing"]:
    print("MISSING=" + ",".join(out["missing"]))