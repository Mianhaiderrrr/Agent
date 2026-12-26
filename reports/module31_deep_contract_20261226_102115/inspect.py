import ast, pathlib, sys

root = pathlib.Path(sys.argv[1])
out = pathlib.Path(sys.argv[2])
main_path = root/"app"/"main.py"
bridge_path = root/"app"/"agent_approval_bridge.py"

main = main_path.read_text(encoding="utf-8-sig")
bridge = bridge_path.read_text(encoding="utf-8-sig")
mt = ast.parse(main)
bt = ast.parse(bridge)

wanted = {
    "request_project_search_execution_approval",
    "decide_project_search_execution_approval",
    "request_project_analysis_execution_approval",
    "decide_project_analysis_execution_approval",
    "request_testing_execution_approval",
    "decide_testing_execution_approval",
    "request_file_change_execution_approval",
    "decide_file_change_execution_approval",
    "execute_approved_project_search",
    "execute_approved_project_analysis",
    "execute_approved_tests",
    "execute_approved_file_change",
}

lines = ["MODULE=31", "=== EXACT LEGACY ROUTE CONTRACTS ==="]
for node in mt.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted:
        lines.append(f"\n### {node.name} (line {node.lineno})")
        lines.append(ast.get_source_segment(main, node))

lines.append("\n=== COMPLETE APPROVAL BRIDGE ===")
for node in bt.body:
    if isinstance(node, ast.ClassDef):
        lines.append(f"\n### class {node.name}")
        lines.append(ast.get_source_segment(bridge, node))
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        lines.append(f"\n### {node.name}")
        lines.append(ast.get_source_segment(bridge, node))

text = "\n".join(lines)
path = out/"deep_contract.txt"
path.write_text(text, encoding="utf-8")
print(f"MODULE=31")
print(f"ROUTES_EXTRACTED={sum(1 for n in mt.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in wanted)}")
print(f"BRIDGE_CLASSES={sum(1 for n in bt.body if isinstance(n,ast.ClassDef))}")
print(f"BRIDGE_METHODS={sum(len([m for m in n.body if isinstance(m,(ast.FunctionDef,ast.AsyncFunctionDef))]) for n in bt.body if isinstance(n,ast.ClassDef))}")
print(f"DETAIL_REPORT={path}")
print("PRODUCTION_FILES_MODIFIED=NO")
