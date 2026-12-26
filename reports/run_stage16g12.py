from pathlib import Path
from datetime import datetime
import shutil, subprocess, sys

root = Path(r"C:\CreatorStudioAI\agent")
runner = root / "reports" / "run_stage16g5.py"
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = root / "reports" / f"stage16g12_runner_backup_{stamp}.py"
shutil.copy2(runner, backup)
print(f"BACKUP={backup}")

text = runner.read_text(encoding="utf-8-sig")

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
    raise RuntimeError("Unittest command anchor mismatch; no patch applied.")

text = text.replace(old, new, 1)
runner.write_text(text, encoding="utf-8")

check = runner.read_text(encoding="utf-8")
if check.count('"-p", "test_permission_executor_bridge.py"') != 1:
    shutil.copy2(backup, runner)
    raise RuntimeError("Command verification failed; runner restored.")

print("TEST_DISCOVERY_COMMAND=VERIFIED")

result = subprocess.run(
    [sys.executable, str(runner)],
    cwd=str(root), capture_output=True, text=True, timeout=360
)
print(result.stdout[-12000:])
if result.stderr:
    print("STDERR:")
    print(result.stderr[-5000:])

if result.returncode:
    print("STAGE16G12=FAILED")
    raise SystemExit(result.returncode)

print("STAGE16G12=PASS")
