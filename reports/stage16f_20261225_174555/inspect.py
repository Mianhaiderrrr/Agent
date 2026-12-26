import ast
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
files = [
    ("app/task_executor.py", "execute_project_search"),
    ("app/project_analysis_executor.py", "execute_project_analysis"),
    ("app/testing_executor.py", "execute_testing"),
    ("app/file_change_executor.py", "execute_file_change"),
]
out = []
for rel, name in files:
    p = root / rel
    src = p.read_text(encoding="utf-8-sig")
    lines = src.splitlines()
    tree = ast.parse(src)
    node = next(
        n for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name == name
    )
    out.append(f"\n{'='*65}\n{rel}: {name}")
    out.extend(f"{i+1}: {lines[i]}" for i in range(node.lineno-1, node.end_lineno))

dest = Path(r"C:\CreatorStudioAI\agent\reports\stage16f_20261225_174555") / "executor_transactions.txt"
dest.write_text("\n".join(out), encoding="utf-8")
print("\n".join(out)[:19000])
print("\nSTAGE16F_INSPECTION=PASS")
print("REPORT=" + str(dest))