import ast
import pathlib
import sys

root = pathlib.Path(sys.argv[1])

def inspect(relative, selected, constants=()):
    path = root / relative
    source = path.read_text(encoding="utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source)

    print(f"\n===== {relative} =====")

    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id in constants:
                    print(f"\n--- CONSTANT {target.id} lines {node.lineno}-{node.end_lineno} ---")
                    print(ast.get_source_segment(source, node))

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in selected:
            start = max(0, node.lineno - 4)
            end = min(len(lines), node.end_lineno)
            print(f"\n--- FUNCTION {node.name} lines {start+1}-{end} ---")
            print("\n".join(f"{i+1}: {lines[i]}" for i in range(start, end)))

inspect(
    "app/permission_engine.py",
    set(),
    {"POLICIES", "RISK_LEVELS"}
)

inspect(
    "app/executor_registry.py",
    set(),
    {"ALLOWED_CATEGORIES"}
)

inspect(
    "app/main.py",
    {
        "decide_task_governance_approval",
        "execute_approved_project_search",
        "execute_approved_project_analysis",
        "execute_approved_tests",
        "execute_approved_file_change",
        "request_project_search_execution_approval",
        "request_project_analysis_execution_approval",
        "request_testing_execution_approval",
        "request_file_change_execution_approval",
        "startup",
    }
)

inspect(
    "app/agent_task_store.py",
    {"claim_next", "transition", "create_task"},
    {"STATUSES", "ALLOWED_TRANSITIONS"}
)