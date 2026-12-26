from pathlib import Path
import ast

root = Path(r"C:\CreatorStudioAI\agent")
path = root / "app" / "main.py"
src = path.read_text(encoding="utf-8-sig")
tree = ast.parse(src)
lines = src.splitlines()

targets = {
    "execute_approved_project_search",
    "execute_approved_project_analysis",
    "execute_approved_tests",
    "execute_approved_file_change",
    "decide_protected_change",
    "decide_project_search_execution",
    "decide_project_analysis_execution",
    "decide_testing_execution",
    "decide_file_change_execution",
}

found = []
for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if node.name in targets or "execution" in node.name.casefold():
            found.append(node)

for node in sorted(found, key=lambda n: n.lineno):
    print(f"\n===== {node.name}: {node.lineno}-{node.end_lineno} =====")
    for i in range(node.lineno - 1, node.end_lineno):
        print(f"{i+1}: {lines[i]}")

print("\n===== ROUTER / DATABASE / STARTUP =====")
for i, line in enumerate(lines, 1):
    low = line.casefold()
    if any(x in low for x in (
        "fastapi(", "include_router", "def db(", "def startup",
        "on_event", "lifespan", "sqlite3.connect", "init_db(",
        "init_permission_db(", "permission_engine"
    )):
        print(f"{i}: {line}")

print("\n===== EXISTING LIVE VERIFIERS =====")
for p in sorted((root / "reports").glob("**/*.py")):
    if any(x in p.name.casefold() for x in ("live", "verify", "stage16")):
        print(p.relative_to(root))

print("\nSTAGE16I_INSPECTION=PASS")
