from pathlib import Path
import ast

root = Path(r"C:\CreatorStudioAI\agent")
for rel in [
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "tests/test_testing_executor.py",
    "tests/test_file_change_executor.py",
]:
    p = root / rel
    src = p.read_text(encoding="utf-8-sig")
    tree = ast.parse(src)
    lines = src.splitlines()
    print(f"\n===== {rel} =====")
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if rel.startswith("app/") or n.name == "setUp":
                print(f"\n--- {n.name}: {n.lineno}-{n.end_lineno} ---")
                for i in range(n.lineno-1, n.end_lineno):
                    print(f"{i+1}: {lines[i]}")
print("\nSTAGE16I_FINAL_INSPECTION=PASS")
