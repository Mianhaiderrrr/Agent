import ast
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
targets = {
    "app/permission_engine.py": {"POLICIES", "RISK_LEVELS", "init_permission_db"},
    "app/executor_registry.py": {"ALLOWED_CATEGORIES"},
    "app/main.py": {
        "startup",
        "validate_task_for_governance",
        "decide_task_governance_approval",
        "request_project_search_execution_approval",
        "decide_project_search_execution_approval",
        "execute_approved_project_search",
        "request_project_analysis_execution_approval",
        "decide_project_analysis_execution_approval",
        "execute_approved_project_analysis",
        "request_testing_execution_approval",
        "decide_testing_execution_approval",
        "execute_approved_tests",
        "request_file_change_execution_approval",
        "decide_file_change_execution_approval",
        "execute_approved_file_change",
    },
    "app/agent_task_store.py": {"STATUSES", "ALLOWED_TRANSITIONS"},
}

for relative, names in targets.items():
    path = root / relative
    text = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(text)
    print(f"\n===== {relative} =====")

    for node in tree.body:
        name = getattr(node, "name", None)
        if name in names:
            print(f"\n--- {name} lines {node.lineno}-{node.end_lineno} ---")
            print(ast.get_source_segment(text, node))

    if relative.endswith("main.py"):
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if any(key in line for key in (
                '@app.post("/api/execute',
                '@app.post("/api/approvals',
                '@app.post("/api/tasks',
                'def execute_approved_',
                'def decide_',
            )):
                start, end = max(0, i-2), min(len(lines), i+5)
                print(f"\n--- ROUTE CONTEXT {start+1}-{end} ---")
                print("\n".join(f"{j+1}: {lines[j]}" for j in range(start, end)))