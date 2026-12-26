import ast, pathlib, sys

root = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])
main_path = root/"app"/"main.py"
bridge_path = root/"app"/"agent_approval_bridge.py"

main = main_path.read_text(encoding="utf-8-sig")
bridge = bridge_path.read_text(encoding="utf-8-sig")
mt, bt = ast.parse(main), ast.parse(bridge)

wanted = {
    "request_project_search_execution_approval",
    "decide_project_search_execution_approval",
    "request_project_analysis_execution_approval",
    "decide_project_analysis_execution_approval",
    "request_testing_execution_approval",
    "decide_testing_execution_approval",
    "request_file_change_execution_approval",
    "decide_file_change_execution_approval",
}

lines = ["MODULE=35", "=== COMPLETE APPROVAL ROUTE SOURCE ==="]

for node in mt.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted:
        lines.extend([
            f"\n{'='*20} {node.name} line={node.lineno} {'='*20}",
            ast.get_source_segment(main, node)
        ])

lines.append("\n=== TASK PLAN VALIDATION CONTRACT ===")
for node in ast.walk(mt):
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        if "task_governance" in ast.get_source_segment(main, node):
            lines.append(ast.get_source_segment(main, node))

for node in ast.walk(mt):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "validate_plan_detail":
        lines.append(ast.get_source_segment(main, node))

lines.append("\n=== COMPLETE CURRENT BRIDGE ===")
for node in bt.body:
    if isinstance(node, ast.ClassDef) and node.name == "AgentApprovalBridge":
        lines.append(ast.get_source_segment(bridge, node))

path = report/"final_contract_source.txt"
path.write_text("\n".join(lines), encoding="utf-8")
print("MODULE=35")
print(f"APPROVAL_ROUTES={sum(1 for n in mt.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in wanted)}")
print(f"BRIDGE_CLASSES={sum(1 for n in bt.body if isinstance(n,ast.ClassDef) and n.name=='AgentApprovalBridge')}")
print(f"CONTRACT_SOURCE={path}")
print("PRODUCTION_FILES_MODIFIED=NO")
