import ast
import hashlib
import os
import sys
from pathlib import Path

main_path = Path(sys.argv[1])
test_path = Path(sys.argv[2])

source = main_path.read_text(encoding="utf-8-sig")
tree = ast.parse(source, filename=str(main_path))
lines = source.splitlines(keepends=True)

# Locate the existing local-auth import without disturbing other imports.
auth_imports = [
    node for node in ast.walk(tree)
    if isinstance(node, ast.ImportFrom)
    and node.module == "app.local_auth"
]
if len(auth_imports) != 1:
    raise RuntimeError(f"Expected one local_auth import, found {len(auth_imports)}")

if "init_permission_db" in source:
    raise RuntimeError("Permission initialization already appears in main.py.")

# Locate the startup function that initializes authentication.
startup_matches = []
for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        calls = [
            child for child in ast.walk(node)
            if isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
        ]
        if any(c.func.id == "init_auth" for c in calls) and any(
            c.func.id == "init_index_db" for c in calls
        ):
            startup_matches.append((node, calls))

if len(startup_matches) != 1:
    raise RuntimeError(
        f"Expected one startup function containing init_auth and init_index_db; "
        f"found {len(startup_matches)}"
    )

startup, calls = startup_matches[0]
auth_calls = [c for c in calls if c.func.id == "init_auth"]
if len(auth_calls) != 1:
    raise RuntimeError("Expected exactly one init_auth call in startup.")

auth_call = auth_calls[0]
auth_line = auth_call.lineno
indent = lines[auth_line - 1][:len(lines[auth_line - 1]) -
    len(lines[auth_line - 1].lstrip())]

# Insert after the complete auth import statement and after init_auth.
import_line = auth_imports[0].end_lineno
startup_line = auth_call.end_lineno

new_lines = list(lines)
new_lines.insert(import_line, "from app.permission_engine import init_permission_db\n")
# The import insertion shifts all later lines by one.
new_lines.insert(startup_line + 1, indent + "init_permission_db(DB_PATH)\n")

updated = "".join(new_lines)
ast.parse(updated, filename=str(main_path))

temp = main_path.with_suffix(".py.stage15c.tmp")
temp.write_text(updated, encoding="utf-8", newline="")
os.replace(temp, main_path)

print("PASS: AST_PATCH_VALID")
print("PASS: AUTH_IMPORT_PRESERVED")
print("PASS: STARTUP_INIT_INSERTED")
print("MAIN_SHA256=" + hashlib.sha256(main_path.read_bytes()).hexdigest())