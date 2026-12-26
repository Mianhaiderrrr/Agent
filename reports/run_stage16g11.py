from pathlib import Path
from datetime import datetime
import shutil, subprocess, sys

root = Path(r"C:\CreatorStudioAI\agent")
runner = root / "reports" / "run_stage16g5.py"
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = root / "reports" / f"stage16g11_runner_backup_{stamp}.py"
shutil.copy2(runner, backup)
print(f"BACKUP={backup}")

text = runner.read_text(encoding="utf-8-sig")
old = '''    def tearDown(self):
        self.tmp.cleanup()'''
new = '''    def tearDown(self):
        import gc, time
        gc.collect()
        for attempt in range(5):
            try:
                self.tmp.cleanup()
                break
            except PermissionError:
                if attempt == 4:
                    raise
                gc.collect()
                time.sleep(0.2)'''

if text.count(old) != 1:
    raise RuntimeError("Teardown anchor mismatch; runner unchanged.")

runner.write_text(text.replace(old, new, 1), encoding="utf-8")
print("TEARDOWN_RETRY_PATCH=VERIFIED")

result = subprocess.run(
    [sys.executable, str(runner)],
    cwd=str(root), capture_output=True, text=True, timeout=360
)
print(result.stdout[-12000:])
if result.stderr:
    print("STDERR:")
    print(result.stderr[-5000:])

if result.returncode:
    print("STAGE16G11=FAILED")
    raise SystemExit(result.returncode)

print("STAGE16G11=PASS")
