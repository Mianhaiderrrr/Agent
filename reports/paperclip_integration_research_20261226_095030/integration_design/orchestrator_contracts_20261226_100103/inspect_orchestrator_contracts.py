import ast
import hashlib
import sys
from pathlib import Path

root = Path(sys.argv[1])
out = Path(sys.argv[2])
targets = {
    "app/main.py": [
        "decide_project_search_execution_approval",
        "decide_project_analysis_execution_approval",
        "decide_testing_execution_approval",
        "decide_file_change_execution_approval",
        "execute_approved_project_search",
        "execute_approved_project_analysis",
        "execute_approved_tests",
        "execute_approved_file_change",
    ],
    "app/agent_task_store.py": [],
    "app/executor_registry.py": [],
}

lines_out = []

def emit(value=""):
    lines_out.append(str(value))

for relative, selected in targets.items():
    path = root / relative
    if not path.is_file():
        emit(f"MISSING: {relative}")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    tree = ast.parse(source)
    lines = source.splitlines()
    emit(f"\n===== {relative} =====")
    emit(f"SHA256={hashlib.sha256(raw).hexdigest()}")

    if relative.endswith("agent_task_store.py"):
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.ClassDef, ast.FunctionDef)):
                start = node.lineno
                end = getattr(node, "end_lineno", start)
                if isinstance(node, ast.ClassDef):
                    emit(f"\n--- CLASS {node.name} lines {start}-{end} ---")
                    for member in node.body:
                        if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            emit(f"METHOD {member.name} lines {member.lineno}-{getattr(member, 'end_lineno', member.lineno)}")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    emit(f"\n--- FUNCTION {node.name} lines {start}-{end} ---")
                    emit("\n".join(lines[start-1:end]))
                else:
                    text = "\n".join(lines[start-1:min(end, start+24)])
                    if any(word in text for word in ("STATUS", "TRANSITION", "MAX_", "ALLOWED_", "CREATE TABLE")):
                        emit(f"\n--- DECLARATION lines {start}-{end} ---")
                        emit(text)
        continue

    if relative.endswith("executor_registry.py"):
        emit("--- IMPORTS / CONSTANTS / PUBLIC FUNCTIONS ---")
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign,
                                 ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = node.lineno
                end = getattr(node, "end_lineno", start)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    emit(f"\n--- FUNCTION {node.name} lines {start}-{end} ---")
                emit("\n".join(lines[start-1:min(end, start+35)]))
        continue

    found = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in selected:
            start = node.lineno
            end = getattr(node, "end_lineno", start)
            found.add(node.name)
            emit(f"\n--- FUNCTION {node.name} lines {start}-{end} ---")
            emit("\n".join(lines[start-1:end]))
    for name in selected:
        if name not in found:
            emit(f"\nNOT_FOUND: {name}")

report = "\n".join(lines_out) + "\n"
(out / "orchestrator_contracts.txt").write_text(report, encoding="utf-8")
print(report[:42000])
print(f"\nREPORT={out / 'orchestrator_contracts.txt'}")
print(f"OUTPUT_TRUNCATED={'YES' if len(report) > 42000 else 'NO'}")
print("PRODUCTION_FILES_MODIFIED=NO")
