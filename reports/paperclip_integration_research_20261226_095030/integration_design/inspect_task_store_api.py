import ast
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
tree = ast.parse(path.read_text(encoding="utf-8-sig"))

for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == "AgentTaskStore":
        for method in node.body:
            if isinstance(method, ast.FunctionDef) and method.name in {
                "__init__", "create_task", "get_task", "list_tasks", "transition"
            }:
                print(f"\n===== {method.name} =====")
                print(ast.unparse(method.args))
                print(ast.get_source_segment(path.read_text(encoding="utf-8-sig"), method))