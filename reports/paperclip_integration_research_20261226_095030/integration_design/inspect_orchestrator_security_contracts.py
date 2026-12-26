import ast
import hashlib
import pathlib
import sys

root = pathlib.Path(sys.argv[1])

def show(path, names=None, include_imports=False):
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    tree = ast.parse(text)
    print(f"\n===== {path.relative_to(root)} =====")
    print("SHA256=" + hashlib.sha256(raw).hexdigest())

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if names is None or node.name in names:
                print(f"\n--- {node.name} lines {node.lineno}-{node.end_lineno} ---")
                print(ast.get_source_segment(text, node))

        elif include_imports and isinstance(node, (ast.Import, ast.ImportFrom)):
            print("IMPORT: " + ast.get_source_segment(text, node))

show(root / "app" / "executor_registry.py", {
    "register_executor", "registered_executors", "execute_registered"
}, True)

show(root / "app" / "permission_engine.py", {
    "classify_action", "authorize_action", "authorize_existing_approval"
}, True)

show(root / "app" / "main.py", {
    "validate_task_for_governance",
    "decide_task_governance_approval",
    "execute_approved_project_search",
    "execute_approved_project_analysis",
    "execute_approved_tests",
    "execute_approved_file_change",
}, True)