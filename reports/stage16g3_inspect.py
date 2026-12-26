import ast
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")

targets = {
    "app/task_executor.py": "execute_project_search",
    "app/project_analysis_executor.py": "execute_project_analysis",
    "app/testing_executor.py": "execute_testing",
    "app/file_change_executor.py": "execute_file_change",
}

for relative, function_name in targets.items():
    path = root / relative
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    functions = [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == function_name
    ]
    if len(functions) != 1:
        raise RuntimeError(f"{relative}: function count={len(functions)}")

    fn = functions[0]
    print(f"\n{relative} :: {function_name}")
    print(f"FUNCTION_LINES={fn.lineno}-{fn.end_lineno}")

    for node in ast.walk(fn):
        if isinstance(node, ast.Assign):
            names = [
                t.id for t in node.targets if isinstance(t, ast.Name)
            ]
            if any(n in ("claim", "claimed", "consume", "consumed", "a", "p", "t") for n in names):
                print(f"ASSIGN={','.join(names)} LINE={node.lineno}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("commit", "rollback"):
                print(f"TRANSACTION={node.func.attr} LINE={node.lineno}")

    for node in ast.walk(fn):
        if isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if any(n in ("claim", "claimed") for n in names):
                print("CLAIM_SOURCE:")
                print("\n".join(source.splitlines()[node.lineno-1:node.end_lineno]))

print("\nSTAGE16G3_AST_INSPECTION=PASS")