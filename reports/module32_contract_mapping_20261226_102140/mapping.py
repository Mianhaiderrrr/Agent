import ast, pathlib, re, sys

root = pathlib.Path(sys.argv[1])
bridge_path = root/"app"/"agent_approval_bridge.py"
main_path = root/"app"/"main.py"

bridge = bridge_path.read_text(encoding="utf-8-sig")
main = main_path.read_text(encoding="utf-8-sig")
bt, mt = ast.parse(bridge), ast.parse(main)

lines = ["MODULE=32", "=== BRIDGE CONTRACT ==="]

for node in bt.body:
    if isinstance(node, ast.ClassDef) and node.name == "AgentApprovalBridge":
        for item in node.body:
            if isinstance(item, ast.Assign):
                names = [t.id for t in item.targets if isinstance(t, ast.Name)]
                if "REQUIRED_ACTIONS" in names:
                    lines.append("REQUIRED_ACTIONS:")
                    lines.append(ast.get_source_segment(bridge, item))
            elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == "validate":
                lines.append("\nVALIDATE METHOD:")
                lines.append(ast.get_source_segment(bridge, item))

wanted = {
    "decide_project_search_execution_approval",
    "decide_project_analysis_execution_approval",
    "decide_testing_execution_approval",
    "decide_file_change_execution_approval",
}

lines.append("\n=== AUTHORITATIVE ROUTE CONTRACTS ===")
for node in mt.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted:
        lines.append(f"\n{node.name}:")
        for n in ast.walk(node):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                value = n.value
                if any(x in value for x in (
                    "authorization", "approved_for_", "ready_for_execution",
                    "protected_file_change", "rejected", "pending",
                    "task_id", "plan_sha256", "category"
                )):
                    lines.append(f"  {value!r}")
            if isinstance(n, ast.Call):
                segment = ast.get_source_segment(main, n) or ""
                if any(x in segment for x in (
                    "json.loads", "hashlib.sha256", "payload.get",
                    "protected_change_approval_id"
                )):
                    lines.append("  " + " ".join(segment.split())[:240])

text = "\n".join(lines)
path = pathlib.Path(sys.argv[2])/"contract_mapping.txt"
path.write_text(text, encoding="utf-8")
print(text)
print(f"\nREPORT={path}")
print("PRODUCTION_FILES_MODIFIED=NO")
