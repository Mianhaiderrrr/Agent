import ast
from pathlib import Path

p = Path(r"C:\CreatorStudioAI\agent\app\main.py")
src = p.read_text(encoding="utf-8-sig")
tree = ast.parse(src)

fn = next(n for n in ast.walk(tree)
          if isinstance(n, ast.FunctionDef)
          and n.name == "decide_protected_change")

print("FUNCTION_LINES", fn.lineno, fn.end_lineno)

for node in ast.walk(fn):
    if isinstance(node, ast.Call):
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else (
            f.id if isinstance(f, ast.Name) else "")
        if name == "authorize_existing_approval":
            print("\nPERMISSION_CALL", node.lineno, node.end_lineno)
            print(ast.get_source_segment(src, node))

        if name == "execute":
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    sql = " ".join(arg.value.split())
                    if "UPDATE approvals" in sql:
                        print("\nAPPROVAL_UPDATE", node.lineno, node.end_lineno)
                        print(sql)

print("\nORDERED FUNCTION SOURCE")
for number, line in enumerate(src.splitlines(), 1):
    if fn.lineno <= number <= fn.end_lineno:
        print(f"{number}: {line}")
