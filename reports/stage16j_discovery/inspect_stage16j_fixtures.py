import ast
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")

targets = {
    "tests/test_task_executor.py": [
        "ExecutorTests", "test_search_and_persist"
    ],
    "tests/test_project_analysis_executor.py": [
        "ProjectAnalysisExecutorTests", "test_analysis_and_persistence"
    ],
    "tests/test_testing_executor.py": [
        "TestingExecutorTests", "test_approved_suite_executes_and_persists"
    ],
    "tests/test_file_change_executor.py": [
        "FileChangeExecutorTests", "test_approved_change_applies_and_persists"
    ],
    "app/main.py": [
        "init_db", "request_protected_change", "decide_protected_change"
    ],
}

for rel, names in targets.items():
    path = root / rel
    src = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(src)
    print("\n" + "=" * 72 + "\nFILE:", rel)

    for name in names:
        node = next((n for n in ast.walk(tree)
                     if isinstance(n, (ast.FunctionDef, ast.ClassDef))
                     and n.name == name), None)
        if node is None:
            print("NOT_FOUND:", name)
            continue

        print(f"\n--- {name}: lines {node.lineno}-{node.end_lineno} ---")
        if isinstance(node, ast.ClassDef):
            selected = [
                n for n in node.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and (n.name in {"setUp", "tearDown"} or n.name.startswith("test_"))
            ]
            for method in selected:
                print(ast.get_source_segment(src, method))
                print()
        else:
            print(ast.get_source_segment(src, node))

print("\nSTAGE16J_FIXTURE_INSPECTION=COMPLETE")
print("SOURCE_FILES_MODIFIED=NO")
