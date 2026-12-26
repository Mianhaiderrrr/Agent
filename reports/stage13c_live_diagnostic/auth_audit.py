import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

import ast
import app.main as main

print("=== LOCAL AUTH SOURCE ===")
p = root / "app" / "local_auth.py"
print(p.read_text(encoding="utf-8"))

print("\n=== MIDDLEWARE ORDER ===")
for i, item in enumerate(main.app.user_middleware):
    print(i, item.cls.__name__, item.kwargs)

print("\n=== AUTH ROUTES ===")
source = (root / "app" / "main.py").read_text(encoding="utf-8")
lines = source.splitlines()
tree = ast.parse(source)

for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if "auth" in node.name.lower() or node.name in {"login", "logout"}:
            print(f"\n--- {node.name} lines {node.lineno}-{node.end_lineno} ---")
            print("\n".join(lines[node.lineno-1:node.end_lineno]))

print("\n=== AUTH TEST FILES ===")
for p in sorted((root / "tests").glob("*auth*")):
    print(p.name, p.stat().st_size, "bytes")
