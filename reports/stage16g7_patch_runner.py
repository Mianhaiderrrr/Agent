from pathlib import Path

p = Path(r"C:\CreatorStudioAI\agent\reports\run_stage16g5.py")
s = p.read_text(encoding="utf-8")

old = '''        [sys.executable, "-m", "unittest",
         "test_permission_executor_bridge"],
        cwd=str(ROOT / "tests"), capture_output=True, text=True, timeout=120
'''

new = '''        [sys.executable, "-m", "unittest", "discover",
         "-s", "tests", "-p", "test_permission_executor_bridge.py"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120
'''

if s.count(old) != 1:
    raise RuntimeError("Focused test-runner anchor mismatch; no patch applied.")

updated = s.replace(old, new, 1)
compile(updated, str(p), "exec")

tmp = p.with_suffix(".py.stage16g7.tmp")
tmp.write_text(updated, encoding="utf-8")
tmp.replace(p)

check = p.read_text(encoding="utf-8")
if new not in check:
    raise RuntimeError("Runner patch verification failed.")

print("PASS: RUNNER_PATCH")