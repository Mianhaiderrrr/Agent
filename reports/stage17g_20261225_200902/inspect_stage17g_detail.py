import ast
from pathlib import Path

root = Path.cwd()

def show_function(path, name):
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            print(f"\n--- {path.name}:{name} lines {node.lineno}-{node.end_lineno} ---")
            for line in source.splitlines()[node.lineno-1:node.end_lineno]:
                print(line)

service = root / "app/protected_change_service.py"
show_function(service, "execute_approved_change")

print("\n===== RELEVANT EXISTING TESTS =====")
for path in sorted((root / "tests").glob("test_*.py")):
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            text = ast.get_source_segment(source, node) or ""
            if any(word in text.lower() for word in (
                "rollback", "original_sha256", "changed after approval",
                "consumed", "expires_at", "expired", "concurrent",
                "permission_approvals", "authorize_action",
            )):
                print(f"\n--- {path.name}:{node.name} lines {node.lineno}-{node.end_lineno} ---")
                print(text)

print("\n===== PERMISSION ENGINE TEST FILES =====")
for path in sorted((root / "tests").glob("test_*permission*.py")):
    print(path.relative_to(root))
