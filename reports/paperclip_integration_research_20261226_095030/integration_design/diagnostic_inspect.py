import ast
import pathlib
import sys
p = pathlib.Path(sys.argv[1])
tree = ast.parse(p.read_text(encoding="utf-8-sig"))
for node in tree.body:
    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        print(f"{type(node).__name__}: {node.name}")
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    print(f"  method: {item.name}")