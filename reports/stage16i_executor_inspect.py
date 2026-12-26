from pathlib import Path
import ast

root = Path(r"C:\CreatorStudioAI\agent")
targets = [
    ("app/task_executor.py", ["execute_project_search"]),
    ("app/project_analysis_executor.py", ["execute_project_analysis"]),
    ("app/testing_executor.py", ["execute_testing_task"]),
    ("app/file_change_executor.py", ["execute_file_change_task"]),
    ("app/permission_engine.py", ["authorize_existing_approval", "init_permission_db"]),
]

for rel, names in targets:
    path = root / rel
    src = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(src)
    lines = src.splitlines()
    print(f"\n######## {rel} ########")
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
            print(f"\n===== {node.name}: {node.lineno}-{node.end_lineno} =====")
            for i in range(node.lineno - 1, node.end_lineno):
                print(f"{i+1}: {lines[i]}")

print("\n===== EXECUTOR TEST FIXTURES =====")
for rel in [
    "tests/test_task_executor.py",
    "tests/test_project_analysis_executor.py",
    "tests/test_testing_executor.py",
    "tests/test_file_change_executor.py",
    "tests/test_permission_executor_bridge.py",
]:
    path = root / rel
    if path.exists():
        src = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(src)
        print(f"\n--- {rel} ---")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith(("setUp", "test_")):
                    print(f"{node.name}: lines {node.lineno}-{node.end_lineno}")

print("\nSTAGE16I_EXECUTOR_INSPECTION=PASS")
