import ast
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
audit = Path(r"C:\CreatorStudioAI\agent\reports\stage16a_approval_20261225_174222")

targets = {
    "app/main.py": [
        "execute_approved_project_search",
        "validate_task_for_governance",
        "decide_task_governance_approval",
        "execute_approved_project_analysis",
        "execute_approved_tests",
        "execute_approved_file_change",
    ],
    "app/executor_registry.py": [
        "execute_registered",
        "execute_project_search",
        "execute_project_analysis",
        "execute_testing_task",
        "execute_file_change_task",
    ],
    "app/task_executor.py": ["execute_project_search"],
    "app/project_analysis_executor.py": ["execute_project_analysis"],
    "app/testing_executor.py": ["execute_testing"],
    "app/file_change_executor.py": ["execute_file_change"],
    "app/task_governance.py": [
        "validate_plan_detail",
        "task_status_after_decision",
    ],
    "tests/test_permission_engine.py": [],
    "tests/test_task_governance.py": [],
    "tests/test_executor_registry.py": [],
}

out = []
for relative, names in targets.items():
    path = root / relative
    if not path.exists():
        continue

    source = path.read_text(encoding="utf-8-sig")
    out.append("\n" + "=" * 75)
    out.append(relative)
    out.append("=" * 75)

    if relative.startswith("tests/"):
        out.append(source)
        continue

    tree = ast.parse(source)
    lines = source.splitlines()

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in names:
                out.append("\n".join(lines[node.lineno-1:node.end_lineno]))
        elif isinstance(node, ast.ClassDef) and relative.endswith("task_governance.py"):
            out.append("\n".join(lines[node.lineno-1:node.end_lineno]))

    if relative.endswith("executor_registry.py"):
        out.append("\n--- MODULE REGISTRATION AND IMPORTS ---")
        out.append("\n".join(lines[:100]))

report = "\n".join(out)
(audit / "approval_flow.txt").write_text(report, encoding="utf-8")
print(report[:18000])
print("\nSTAGE16A_INSPECTION=PASS")
print("REPORT=" + str(audit / "approval_flow.txt"))