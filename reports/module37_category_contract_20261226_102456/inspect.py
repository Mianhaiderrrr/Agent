import ast, pathlib, sys

root = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])

targets = [
    root/"tests"/"test_agent_approval_bridge.py",
    root/"app"/"task_governance.py",
    root/"app"/"agent_approval_bridge.py",
]

out = ["MODULE=37"]
for path in targets:
    src = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(src)
    out.append(f"\n===== {path.relative_to(root)} =====")

    if path.name == "test_agent_approval_bridge.py":
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                out.append(ast.get_source_segment(src, node))
    elif path.name == "task_governance.py":
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if any(x in node.name for x in ("validate_plan", "parse", "category")):
                    out.append(ast.get_source_segment(src, node))
    else:
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "AgentApprovalBridge":
                out.append(ast.get_source_segment(src, node))

dest = report/"category_contract.txt"
dest.write_text("\n".join(out), encoding="utf-8")
print(f"MODULE=37")
print(f"REPORT={dest}")
print("PRODUCTION_FILES_MODIFIED=NO")
