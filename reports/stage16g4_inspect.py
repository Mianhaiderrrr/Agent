from pathlib import Path
import ast

root = Path(r"C:\CreatorStudioAI\agent")

checks = {
    "app/permission_engine.py": [
        "classify_action", "_details_hash", "_audit",
        "authorize_action", "audit_history"
    ],
    "app/task_executor.py": ["execute_project_search"],
    "app/project_analysis_executor.py": ["execute_project_analysis"],
    "app/testing_executor.py": ["execute_testing"],
    "app/file_change_executor.py": ["execute_file_change"],
}

for rel, names in checks.items():
    path = root / rel
    source = path.read_text(encoding="utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source)
    print(f"\n{'='*25} {rel} {'='*25}")

    nodes = [
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and n.name in names
    ]
    for node in sorted(nodes, key=lambda n: n.lineno):
        start = max(1, node.lineno - 2)
        end = min(len(lines), node.end_lineno + 2)
        print(f"\n--- {node.name}: lines {start}-{end} ---")
        print("\n".join(f"{i}: {lines[i-1]}" for i in range(start, end+1)))

    if rel.endswith("file_change_executor.py"):
        for i, line in enumerate(lines, 1):
            if "Reserve both approvals" in line or "task_approval" in line:
                start, end = max(1, i-8), min(len(lines), i+32)
                print(f"\n--- FILE CHANGE RESERVATION CONTEXT {start}-{end} ---")
                print("\n".join(f"{j}: {lines[j-1]}" for j in range(start, end+1)))
                break

print("\nSTAGE16G4_INSPECTION=PASS")