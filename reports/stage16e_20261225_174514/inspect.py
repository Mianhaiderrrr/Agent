import ast
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
targets = {
 "app/permission_engine.py": [
   "authorize_action", "audit_history"
 ],
 "app/executor_registry.py": [
   "execute_registered", "execute_project_search",
   "execute_project_analysis", "execute_testing_task",
   "execute_file_change_task"
 ],
 "app/project_analysis_executor.py": ["execute_project_analysis"],
 "app/file_change_executor.py": ["execute_file_change"],
 "app/testing_executor.py": ["execute_testing"],
}
out = []
for rel, wanted in targets.items():
    p = root / rel
    src = p.read_text(encoding="utf-8-sig")
    lines = src.splitlines()
    tree = ast.parse(src)
    out.append("\n" + "="*68 + "\n" + rel)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted:
            out.append(f"\n### {node.name} ({node.lineno}-{node.end_lineno})")
            out.extend(lines[node.lineno-1:node.end_lineno])
    if rel.endswith("executor_registry.py"):
        out.append("\n### MODULE CONSTANTS")
        out.extend(lines[:min(100, len(lines))])
report = "\n".join(out)
dest = Path(r"C:\CreatorStudioAI\agent\reports\stage16e_20261225_174514") / "boundary_details.txt"
dest.write_text(report, encoding="utf-8")
print(report[:22000])
print("\nSTAGE16E_INSPECTION=PASS")
print("REPORT=" + str(dest))