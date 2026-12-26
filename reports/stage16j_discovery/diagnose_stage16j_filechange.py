import ast
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")

targets = {
    "app/file_change_executor.py": [
        "execute_file_change"
    ],
    "reports/stage16j_discovery/run_stage16j_isolated.py": [
        "run_file_change_mock",
        "main_run"
    ],
}

for rel, names in targets.items():
    path = root / rel
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)

    print("\n" + "=" * 75)
    print("FILE:", rel)

    for name in names:
        node = next(
            (n for n in ast.walk(tree)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
             and n.name == name),
            None
        )
        if node:
            print(f"\n--- {name}: {node.lineno}-{node.end_lineno} ---")
            print(ast.get_source_segment(source, node))

print("\nSOURCE_FILES_MODIFIED=NO")
