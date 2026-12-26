from pathlib import Path
import ast, hashlib, json

ROOT = Path(__file__).resolve().parents[2]
FILES = [
    "app/main.py",
    "app/permission_engine.py",
    "app/protected_change_service.py",
    "app/file_change_executor.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/dependency_graph.py",
    "app/dependency_intelligence.py",
    "app/local_auth.py",
    "app/local_security.py",
]

for relative in FILES:
    path = ROOT / relative
    if not path.is_file():
        print(f"MISSING {relative}")
        continue
    raw = path.read_bytes()
    ast.parse(raw.decode("utf-8-sig"), filename=relative)
    print(f"OK {relative} SHA256={hashlib.sha256(raw).hexdigest()}")

print("\n=== SECURITY ENTRYPOINTS ===")
for relative in FILES:
    path = ROOT / relative
    if not path.is_file():
        continue
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(word in node.name.lower() for word in (
                "execute", "authorize", "approve", "protect",
                "permission", "rollback", "validate", "change"
            )):
                print(f"{relative}:{node.lineno} {node.name}")

print("\n=== TEST INVENTORY ===")
tests = ROOT / "tests"
for path in sorted(tests.glob("test_*.py")):
    print(f"{path.relative_to(ROOT)} ({len(path.read_text(encoding='utf-8-sig').splitlines())} lines)")
