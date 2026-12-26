from pathlib import Path
from datetime import datetime
import shutil, subprocess, sys

root = Path(r"C:\CreatorStudioAI\agent")
runner = root / "reports" / "run_stage16g5.py"
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = root / "reports" / f"stage16g8_runner_backup_{stamp}.py"

original = runner.read_bytes()
shutil.copy2(runner, backup)
print(f"BACKUP={backup}")

text = original.decode("utf-8-sig")
old = '''    result = subprocess.run(
        [sys.executable, "-m", "unittest",
         "test_permission_executor_bridge"],
        cwd=str(ROOT / "tests"),
        capture_output=True, text=True, timeout=120
    )'''

new = '''    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover",
         "-s", "tests", "-p", "test_permission_executor_bridge.py"],
        cwd=str(ROOT),
        capture_output=True, text=True, timeout=120
    )'''

if text.count(old) != 1:
    raise RuntimeError("Exact four-line runner block mismatch; no patch applied.")

patched = text.replace(old, new, 1)
runner.write_text(patched, encoding="utf-8")
if "discover" not in runner.read_text(encoding="utf-8"):
    runner.write_bytes(original)
    raise RuntimeError("Patch verification failed; runner restored.")

print("RUNNER_PATCH=VERIFIED")

try:
    result = subprocess.run(
        [sys.executable, str(runner)],
        cwd=str(root), text=True, capture_output=True, timeout=300
    )
    print(result.stdout[-10000:])
    if result.stderr:
        print("STDERR:")
        print(result.stderr[-5000:])
    if result.returncode:
        raise RuntimeError(f"G5 runner exit code: {result.returncode}")
    print("STAGE16G8=PASS")
except Exception:
    runner.write_bytes(original)
    if runner.read_bytes() != original:
        raise RuntimeError("Runner rollback verification failed.")
    print("RUNNER_ROLLBACK=VERIFIED")
    raise
