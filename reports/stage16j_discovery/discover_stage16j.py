import ast
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
targets = [
    "app/main.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/permission_engine.py",
    "tests/test_permission_executor_bridge.py",
    "tests/test_task_executor.py",
    "tests/test_project_analysis_executor.py",
    "tests/test_testing_executor.py",
    "tests/test_file_change_executor.py",
]

for rel in targets:
    p = root / rel
    if not p.exists():
        print("MISSING:", rel)
        continue

    src = p.read_text(encoding="utf-8-sig")
    print("\n" + "=" * 65)
    print("FILE:", rel)

    if p.suffix == ".py":
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.col_offset == 0:
                    print(
                        f"FUNCTION {node.name} "
                        f"LINES {node.lineno}-{node.end_lineno}"
                    )
            elif isinstance(node, ast.ClassDef) and node.col_offset == 0:
                print(f"CLASS {node.name} LINE {node.lineno}")

    if rel.startswith("tests/"):
        print("--- TEST METHODS ---")
        for line in src.splitlines():
            if line.strip().startswith("def test_"):
                print(line.strip())

print("\nSTAGE16J_DISCOVERY=COMPLETE")
print("SOURCE_FILES_MODIFIED=NO")
print("PRODUCTION_SERVERS=UNCHANGED")
