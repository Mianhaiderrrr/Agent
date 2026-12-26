import ast
import sys
import unittest
from pathlib import Path

root = Path.cwd()
sys.path.insert(0, str(root))

print("=== ENCODING AUDIT ===")
files = [
    "app/dependency_graph.py",
    "app/dependency_intelligence.py",
    "app/file_change_executor.py",
    "app/testing_executor.py",
]
for name in files:
    p = root / name
    raw = p.read_bytes()
    print(name, "BOM=", raw.startswith(b"\xef\xbb\xbf"))
    try:
        compile(raw.decode("utf-8-sig"), str(p), "exec")
        print("  UTF8_SIG_COMPILE=PASS")
    except Exception as e:
        print("  UTF8_SIG_COMPILE=FAIL", repr(e))

print("\n=== TEST DIRECTORY ===")
tests = root / "tests"
print("EXISTS:", tests.exists())
print("INIT:", (tests / "__init__.py").exists())
print("TEST_FILES:", len(list(tests.glob("test_*.py"))))

print("\n=== TEST DISCOVERY ===")
for top in (str(root), str(tests)):
    try:
        suite = unittest.defaultTestLoader.discover(
            start_dir=top,
            pattern="test_*.py",
            top_level_dir=str(root)
        )
        print("TOP:", top, "COUNT:", suite.countTestCases())
    except Exception as e:
        print("TOP:", top, "ERROR:", repr(e))

print("\n=== FRONTEND LOGOUT / AUTH ===")
html = (root / "app/static/index.html").read_text(encoding="utf-8-sig")
for i, line in enumerate(html.splitlines(), 1):
    if any(x in line.lower() for x in ("logout", "authboot", "authenticated", "authpanel")):
        print(f"{i}: {line[:300]}")

print("\n=== AUTH COOKIE SOURCE ===")
main = (root / "app/main.py").read_text(encoding="utf-8-sig")
for i, line in enumerate(main.splitlines(), 1):
    if "set_cookie" in line or "delete_cookie" in line or "httponly" in line.lower() or "samesite" in line.lower():
        print(f"{i}: {line.strip()}")

print("\n=== TEST IMPORT CHECK ===")
try:
    import app
    print("APP_IMPORT=PASS", app.__file__)
except Exception as e:
    print("APP_IMPORT=FAIL", repr(e))
