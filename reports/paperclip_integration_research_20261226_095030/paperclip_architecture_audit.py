import ast
import hashlib
import json
from pathlib import Path

root = Path.cwd()
files = [
    "app/main.py",
    "app/executor_registry.py",
    "app/permission_engine.py",
    "app/protected_change_service.py",
    "app/local_auth.py",
    "app/local_security.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
]
result = {"parsed": [], "missing": [], "hashes": {}, "functions": {}}
for rel in files:
    path = root / rel
    if not path.exists():
        result["missing"].append(rel)
        continue
    data = path.read_bytes()
    text = data.decode("utf-8-sig")
    tree = ast.parse(text, filename=rel)
    result["parsed"].append(rel)
    result["hashes"][rel] = hashlib.sha256(data).hexdigest()
    result["functions"][rel] = [
        node.name for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
print(json.dumps(result, indent=2))
if result["missing"]:
    raise SystemExit(2)
