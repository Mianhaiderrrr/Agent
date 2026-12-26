import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import os
os.chdir(ROOT)

def section(name):
    print("\n=== " + name + " ===")

def show_matches(path, terms, radius=2):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    hits = [i for i, line in enumerate(lines)
            if any(term in line.lower() for term in terms)]
    shown = set()
    for i in hits:
        for j in range(max(0, i-radius), min(len(lines), i+radius+1)):
            if j not in shown:
                print(f"{j+1}: {lines[j][:240]}")
                shown.add(j)

section("ENVIRONMENT")
print("ROOT:", ROOT)
print("APP_DIR:", (ROOT / "app").is_dir())
print("PYTHON_PATH:", sys.path[0])

section("APPLICATION COMPILE")
errors = []
for path in (ROOT / "app").rglob("*.py"):
    try:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
    except Exception as exc:
        errors.append((str(path), repr(exc)))
print("COMPILE_ERRORS:", errors)
print("COMPILE:", "PASS" if not errors else "FAIL")

section("COOKIE IMPLEMENTATION")
main = ROOT / "app" / "main.py"
auth = ROOT / "app" / "local_auth.py"
for path in (main, auth):
    print("\nFILE:", path.name)
    show_matches(path, ["httponly", "samesite", "set_cookie", "delete_cookie",
                        "cookie_name", "max_age", "secure="])

section("FRONTEND AUTH IMPLEMENTATION")
front = ROOT / "app" / "static" / "index.html"
show_matches(front, ["/api/auth/", "auth/logout", "logout", "authstatus",
                     "auth_status", "credentials", "jarvis_session",
                     "x-jarvis-request", "authsetup", "authlogin"], radius=3)

section("API ROUTES AND MIDDLEWARE")
tree = ast.parse(main.read_text(encoding="utf-8"))
routes = []
for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        for dec in node.decorator_list:
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                if isinstance(dec.func.value, ast.Name) and dec.func.value.id == "app":
                    if dec.func.attr in ("get", "post", "put", "patch", "delete"):
                        route = next((kw.value.value for kw in dec.keywords
                                      if kw.arg == "path" and isinstance(kw.value, ast.Constant)), None)
                        if route is None and dec.args and isinstance(dec.args[0], ast.Constant):
                            route = dec.args[0].value
                        if route:
                            routes.append((dec.func.attr.upper(), route, node.name))
print("API_ROUTE_COUNT:", len(routes))
for item in sorted(routes):
    if "/auth/" in item[1]:
        print("AUTH_ROUTE:", *item)
for line_no, line in enumerate(main.read_text(encoding="utf-8").splitlines(), 1):
    if "add_middleware" in line or "LocalAuthenticationMiddleware" in line or "LocalBrowserSecurityMiddleware" in line:
        print(f"MIDDLEWARE {line_no}: {line.strip()}")

section("FULL UNIT TEST SUITE")
suite = unittest.defaultTestLoader.discover(
    str(ROOT / "tests"), pattern="test*.py", top_level_dir=str(ROOT)
)
result = unittest.TextTestRunner(verbosity=1).run(suite)
print("TESTS_RUN:", result.testsRun)
print("TEST_FAILURES:", len(result.failures))
print("TEST_ERRORS:", len(result.errors))
print("UNIT_TEST_RESULT:", "PASS" if result.wasSuccessful() else "FAIL")

if not result.wasSuccessful():
    for test, err in result.failures + result.errors:
        print("FAILED_TEST:", test)
        print(err[-2500:])

print("\nSTAGE13E_CORRECTED_DIAGNOSTIC:",
      "PASS" if result.wasSuccessful() and not errors else "FAIL")
