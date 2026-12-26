import ast
import sys
import unittest
from pathlib import Path

root = Path.cwd()
errors = []
results = []

def check(name, passed, detail=""):
    status = "PASS" if passed else "FAIL"
    results.append(f"{status}: {name} {detail}")
    print(results[-1])
    if not passed:
        errors.append(name)

# 1. Compile every application Python module.
import py_compile
modules = list((root / "app").rglob("*.py"))
compile_errors = []

for path in modules:
    try:
        py_compile.compile(str(path), doraise=True)
    except Exception as exc:
        compile_errors.append(f"{path}: {exc}")

check("APPLICATION_COMPILE", not compile_errors,
      f"modules={len(modules)} errors={compile_errors[:5]}")

# 2. Static API route inventory.
main_path = root / "app" / "main.py"
source = main_path.read_text(encoding="utf-8")
tree = ast.parse(source)

routes = []
for node in ast.walk(tree):
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        continue
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call):
            func = decorator.func
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                if func.value.id == "app" and func.attr in (
                    "get", "post", "put", "patch", "delete"
                ):
                    path = decorator.args[0].value if decorator.args and isinstance(
                        decorator.args[0], ast.Constant
                    ) else "dynamic"
                    if isinstance(path, str) and path.startswith("/api/"):
                        routes.append((func.attr.upper(), path, node.name))

check("API_ROUTE_INVENTORY", bool(routes),
      f"api_routes={len(routes)}")

# 3. Middleware and auth route configuration.
check("AUTH_MIDDLEWARE_REGISTERED",
      "app.add_middleware(LocalAuthenticationMiddleware, db_path=DB_PATH)" in source)

check("BROWSER_SECURITY_MIDDLEWARE_REGISTERED",
      "app.add_middleware(LocalBrowserSecurityMiddleware)" in source)

check("AUTH_MIDDLEWARE_ORDER",
      source.find("app.add_middleware(LocalAuthenticationMiddleware") <
      source.find("app.add_middleware(LocalBrowserSecurityMiddleware)"),
      "Browser middleware should be outermost.")

expected = {
    "/api/auth/status",
    "/api/auth/setup",
    "/api/auth/login"
}
actual = {path for _, path, _ in routes}
check("AUTH_PUBLIC_ENDPOINTS_PRESENT",
      expected.issubset(actual),
      f"missing={sorted(expected - actual)}")

check("LOGOUT_ENDPOINT_PRESENT",
      "/api/auth/logout" in actual)

# 4. Middleware protection implementation.
auth_path = root / "app" / "local_auth.py"
auth_source = auth_path.read_text(encoding="utf-8")

for marker, label in [
    ("verify_session(self.db_path, token)", "SESSION_VALIDATION"),
    ("httponly", "HTTPONLY_COOKIE"),
    ("samesite", "SAMESITE_COOKIE"),
]:
    check(label, marker in auth_source.lower())

# 5. Frontend integration markers.
html_path = root / "app" / "static" / "index.html"
html = html_path.read_text(encoding="utf-8")

for marker, label in [
    ("/api/auth/status", "FRONTEND_AUTH_STATUS"),
    ("/api/auth/setup", "FRONTEND_ACCOUNT_SETUP"),
    ("/api/auth/login", "FRONTEND_LOGIN"),
    ("/api/auth/logout", "FRONTEND_LOGOUT"),
    ("jarvis_session", "FRONTEND_SESSION_REFERENCE"),
]:
    check(label, marker in html)

check("FRONTEND_CSRF_HEADER",
      "X-Jarvis-Request" in html)

# 6. Full regression test suite.
print("\n=== FULL UNIT TEST SUITE ===")
loader = unittest.TestLoader()
suite = loader.discover(str(root / "tests"))
runner = unittest.TextTestRunner(verbosity=1)
test_result = runner.run(suite)

check("FULL_UNIT_TEST_SUITE",
      test_result.wasSuccessful(),
      f"tests_run={test_result.testsRun} failures={len(test_result.failures)} errors={len(test_result.errors)}")

# 7. Final route inventory.
print("\n=== API ROUTES ===")
for method, path, name in sorted(routes):
    print(f"{method:7} {path:55} {name}")

print("\n=== AUDIT SUMMARY ===")
print(f"APP_MODULES={len(modules)}")
print(f"API_ROUTES={len(routes)}")
print(f"UNIT_TESTS={test_result.testsRun}")
print(f"AUDIT_FAILURES={len(errors)}")

for error in errors:
    print("AUDIT_FAILURE:", error)

sys.exit(1 if errors else 0)
