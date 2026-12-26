from pathlib import Path
import os
import ast

root = Path(os.environ["STAGE16N_ROOT"])
path = root / "app/file_change_executor.py"
source = path.read_text(encoding="utf-8-sig")
tree = ast.parse(source)

definitions = [
    node.name for node in ast.walk(tree)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    and node.name == "execute_approved_change"
]

if len(definitions) != 1:
    raise SystemExit("Writer definition is not unique in file_change_executor.py")

print("PASS: PROTECTED_WRITER_DEFINITION")
