import ast
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
audit = Path(r"C:\CreatorStudioAI\agent\reports\stage16b_final_20261225_174310")

spec = {
    "app/main.py": [
        "execute_approved_project_search",
        "execute_approved_project_analysis",
        "execute_approved_tests",
        "execute_approved_file_change",
        "decide_task_governance_approval",
    ],
    "app/testing_executor.py": ["execute_testing"],
    "app/file_change_executor.py": ["execute_file_change"],
    "tests/test_permission_engine.py": [],
    "tests/test_testing_executor.py": [],
    "tests/test_file_change_executor.py": [],
}

out = []
for relative, functions in spec.items():
    path = root / relative
    if not path.exists():
        continue

    source = path.read_text(encoding="utf-8-sig")
    lines = source.splitlines()
    out.append("\n" + "=" * 70 + "\n" + relative + "\n" + "=" * 70)

    if relative.startswith("tests/"):
        out.extend(lines)
        continue

    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in functions:
                out.extend(lines[node.lineno-1:node.end_lineno])

report = "\n".join(out)
(audit / "stage16b_approval_boundary.txt").write_text(
    report, encoding="utf-8"
)
print(report[:16000])
print("\nSTAGE16B_INSPECTION=PASS")
print("REPORT=" + str(audit / "stage16b_approval_boundary.txt"))