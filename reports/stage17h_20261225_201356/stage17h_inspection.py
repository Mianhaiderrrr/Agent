import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = [
    "app/main.py",
    "app/protected_change_service.py",
    "app/permission_engine.py",
    "app/protection_manager.py",
    "app/file_change_executor.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
]

TERMS = (
    "execute_approved_change",
    "write_text",
    "rollback",
    "authorize_existing_approval",
    "authorize_action",
    "approval",
    "protected_change",
)

for relative in FILES:
    path = ROOT / relative
    if not path.exists():
        continue

    source = path.read_text(encoding="utf-8-sig")
    lines = source.splitlines()
    print(f"\n===== {relative} =====")

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        print("AST_ERROR:", exc)
        continue

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            segment = lines[node.lineno - 1:node.end_lineno]
            matching = [
                (node.lineno + i, line)
                for i, line in enumerate(segment)
                if any(term in line for term in TERMS)
            ]
            if matching:
                print(f"\n--- {node.name}: lines {node.lineno}-{node.end_lineno} ---")
                for number, line in matching[:35]:
                    print(f"{number}: {line.strip()}")
