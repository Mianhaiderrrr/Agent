import ast
import hashlib
import sys
from pathlib import Path

root = Path(sys.argv[1])
output = []

def emit(value=""):
    output.append(str(value))

def inspect_file(relative, names=None, include_methods=False, constants=()):
    path = root / relative
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source)

    emit(f"\n{'='*20} {relative} {'='*20}")
    emit(f"SHA256={hashlib.sha256(raw).hexdigest()}")

    for node in tree.body:
        name = getattr(node, "name", None)

        selected = (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and (names is None or name in names)
        )

        if selected:
            start = node.lineno
            end = getattr(node, "end_lineno", start)
            emit(f"\n--- {type(node).__name__} {name} lines {start}-{end} ---")
            emit("\n".join(lines[start-1:end]))

            if include_methods and isinstance(node, ast.ClassDef):
                for member in node.body:
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        a = member.lineno
                        b = getattr(member, "end_lineno", a)
                        emit(f"\n--- METHOD {member.name} lines {a}-{b} ---")
                        emit("\n".join(lines[a-1:b]))

        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            assigned = [
                t.id for t in targets if isinstance(t, ast.Name)
            ]
            if any(n in constants for n in assigned):
                a = node.lineno
                b = getattr(node, "end_lineno", a)
                emit(f"\n--- CONSTANT {','.join(assigned)} lines {a}-{b} ---")
                emit("\n".join(lines[a-1:b]))

    return source

inspect_file(
    "app/permission_engine.py",
    names={
        "classify_action",
        "authorize_action",
        "authorize_existing_approval",
        "init_permission_db",
    },
    constants={"POLICIES", "RISK_LEVELS"},
)

inspect_file(
    "app/agent_task_store.py",
    names={"AgentTaskStore"},
    include_methods=True,
    constants={"STATUSES", "ALLOWED_TRANSITIONS"},
)

inspect_file(
    "app/main.py",
    names={
        "db",
        "startup",
        "request_project_search_execution_approval",
        "request_project_analysis_execution_approval",
        "request_testing_execution_approval",
        "request_file_change_execution_approval",
        "validate_task_for_governance",
        "decide_task_governance_approval",
    },
    constants={"DB_PATH"},
)

report = "\n".join(output) + "\n"
destination = Path(sys.argv[2]) / "policy_contracts.txt"
destination.write_text(report, encoding="utf-8")

print(report[:44000])
print(f"\nREPORT={destination}")
print(f"OUTPUT_TRUNCATED={'YES' if len(report) > 44000 else 'NO'}")
print("PRODUCTION_FILES_MODIFIED=NO")
