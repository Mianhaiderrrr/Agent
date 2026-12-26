import ast
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
path = root / "app" / "main.py"
source = path.read_text(encoding="utf-8-sig")
lines = source.splitlines()
tree = ast.parse(source)

terms = (
    "approval", "execute", "governance",
    "protected", "testing", "project_search",
    "project_analysis"
)

out = []
for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if any(term in node.name.lower() for term in terms):
            out.append(f"\n### {node.name} LINES {node.lineno}-{node.end_lineno}")
            out.extend(lines[node.lineno-1:node.end_lineno])

for i, line in enumerate(lines):
    if any(x in line for x in (
        'action="', "action='", "ACTION =",
        "PROTECTED_ACTION =", "APPROVED ="
    )):
        out.append(f"\nCONSTANT/ROUTE {i+1}: {line.strip()}")

report = "\n".join(out)
destination = Path(r"C:\CreatorStudioAI\agent\reports\stage16c_20261225_174348") / "approval_routes.txt"
destination.write_text(report, encoding="utf-8")
print(report[:18000])
print("\nSTAGE16C_INSPECTION=PASS")
print("REPORT=" + str(destination))