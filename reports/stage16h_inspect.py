import ast
from pathlib import Path

p = Path(r"C:\CreatorStudioAI\agent\app\main.py")
src = p.read_text(encoding="utf-8-sig")
tree = ast.parse(src)

for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if "protected" in node.name.casefold():
            print(f"\n===== {node.name}: lines {node.lineno}-{node.end_lineno} =====")
            lines = src.splitlines()
            for i in range(node.lineno-1, node.end_lineno):
                print(f"{i+1}: {lines[i]}")

print("\n===== PERMISSION IMPORTS =====")
for i, line in enumerate(src.splitlines(), 1):
    if "permission_engine" in line or "init_permission_db" in line:
        print(f"{i}: {line}")

print("\nSTAGE16H_INSPECTION=PASS")
