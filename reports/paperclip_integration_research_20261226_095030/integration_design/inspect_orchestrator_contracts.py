import ast
import hashlib
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
targets = [
    root / "app" / "agent_task_store.py",
    root / "app" / "executor_registry.py",
    root / "app" / "permission_engine.py",
    root / "app" / "main.py",
]

for path in targets:
    if not path.exists():
        print(f"\nMISSING: {path.relative_to(root)}")
        continue

    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    tree = ast.parse(text)

    print(f"\n===== {path.relative_to(root)} =====")
    print(f"SHA256={hashlib.sha256(raw).hexdigest()}")

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            print(f"{type(node).__name__}: {node.name}")
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        print(f"  method: {item.name}{ast.unparse(item.args)}")

    if path.name == "main.py":
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                line = ast.get_source_segment(text, node)
                if line and any(k in line.lower() for k in ("permission", "executor", "auth", "task")):
                    print(f"IMPORT: {line}")