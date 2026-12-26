import ast
import sqlite3
from pathlib import Path

root = Path.cwd()
print("ROOT:", root)
print("\n=== AUTH SOURCE: DATABASE AND SESSION FUNCTIONS ===")
p = root / "app" / "local_auth.py"
src = p.read_text(encoding="utf-8")
tree = ast.parse(src)

wanted = {"_connect", "init_auth", "verify_session", "revoke_session"}
for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted:
        print(f"\n--- {node.name} lines {node.lineno}-{node.end_lineno} ---")
        print("\n".join(src.splitlines()[node.lineno-1:node.end_lineno]))

print("\n=== MAIN AUTH WIRING ===")
p = root / "app" / "main.py"
src = p.read_text(encoding="utf-8")
lines = src.splitlines()
for i, line in enumerate(lines):
    if any(term in line for term in (
        "AUTH_KEY_PATH", "DB_PATH", "init_auth(",
        "LocalAuthenticationMiddleware", "post_auth_logout",
        "revoke_session(", "add_middleware("
    )):
        lo, hi = max(0, i-2), min(len(lines), i+5)
        print(f"\n--- main.py lines {lo+1}-{hi} ---")
        print("\n".join(lines[lo:hi]))

print("\n=== LIVE TEST DATABASES ===")
for p in sorted((root / "reports" / "stage13d_live_8773").glob("*.sqlite*")):
    print("\nDB:", p, "SIZE:", p.stat().st_size)
    try:
        con = sqlite3.connect(str(p))
        tables = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        print("TABLES:", [x[0] for x in tables])
        con.close()
    except Exception as e:
        print("DB_ERROR:", repr(e))

print("\n=== PROJECT DATABASE AUTH TABLES ===")
p = root / "jarvis.sqlite3"
print("PATH:", p, "EXISTS:", p.exists())
if p.exists():
    con = sqlite3.connect(str(p))
    tables = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'auth_%' ORDER BY name"
    ).fetchall()
    print("AUTH_TABLES:", [x[0] for x in tables])
    con.close()
