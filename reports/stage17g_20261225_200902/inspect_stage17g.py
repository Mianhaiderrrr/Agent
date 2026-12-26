import ast
from pathlib import Path

root = Path.cwd()
targets = {
    "app/permission_engine.py": (
        "authorize_existing_approval",
        "authorize_action",
        "classify_action",
    ),
    "app/protected_change_service.py": (
        "execute_approved_change",
    ),
    "tests": (),
}

for name, functions in targets.items():
    path = root / name
    print(f"\n===== {name} =====")

    if name == "tests":
        for file in sorted(path.glob("test_*.py")):
            text = file.read_text(encoding="utf-8-sig")
            hits = [
                line.strip()
                for line in text.splitlines()
                if any(word in line.lower() for word in (
                    "replay", "expired", "expiry", "rollback",
                    "original_sha256", "permission", "approval",
                    "protected", "conflict",
                ))
            ]
            if hits:
                print(f"\n--- {file.name} ---")
                for line in hits[:35]:
                    print(line)
        continue

    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in functions:
            print(f"\n--- {node.name}: lines {node.lineno}-{node.end_lineno} ---")
            for line in source.splitlines()[node.lineno-1:node.end_lineno]:
                print(line)
