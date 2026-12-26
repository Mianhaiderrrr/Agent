import sys, unittest
from pathlib import Path

root = Path.cwd()
sys.path.insert(0, str(root))
tests = root / "tests"

print("=== CORRECTED TEST DISCOVERY ===")
try:
    suite = unittest.defaultTestLoader.discover(
        start_dir=str(tests),
        pattern="test_*.py"
    )
    print("DISCOVERED_TESTS:", suite.countTestCases())
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    print("TESTS_RUN:", result.testsRun)
    print("FAILURES:", len(result.failures))
    print("ERRORS:", len(result.errors))
except Exception as e:
    print("DISCOVERY_ERROR:", repr(e))

print("\n=== FRONTEND STRUCTURE ===")
p = root / "app/static/index.html"
lines = p.read_text(encoding="utf-8-sig").splitlines()
for i, line in enumerate(lines, 1):
    if any(x in line.lower() for x in (
        "appgrid", "header", "toolbar", "refresh()", "authpanel"
    )):
        print(f"{i}: {line[:240]}")

print("\n=== FRONTEND END SECTION ===")
for i in range(max(0, len(lines)-35), len(lines)):
    print(f"{i+1}: {lines[i][:240]}")

print("\n=== SOURCE STATUS ===")
for name in ("app/main.py", "app/local_auth.py",
             "app/static/index.html"):
    p = root / name
    print(name, "BYTES:", p.stat().st_size)
