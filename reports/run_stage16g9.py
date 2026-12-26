from pathlib import Path
from datetime import datetime
import shutil, subprocess, sys, re

root = Path(r"C:\CreatorStudioAI\agent")
runner = root / "reports" / "run_stage16g5.py"
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = root / "reports" / f"stage16g9_runner_backup_{stamp}.py"
shutil.copy2(runner, backup)
print(f"BACKUP={backup}")

text = runner.read_text(encoding="utf-8-sig")
start = text.index("test_source =")
end = text.index("    test_path =", start)
chunk = text[start:end]

if "self.con = sqlite3.connect" not in chunk:
    raise RuntimeError("Expected fixture connection not found; no patch applied.")

pattern = r"(?m)^([ \t]*)self\.tmp\.cleanup\(\)$"
matches = list(re.finditer(pattern, chunk))
if len(matches) != 1:
    raise RuntimeError(f"Expected one fixture cleanup, found {len(matches)}.")

m = matches[0]
indent = m.group(1)
replacement = (
    f"{indent}con = getattr(self, 'con', None)\n"
    f"{indent}if con is not None:\n"
    f"{indent}    con.close()\n"
    f"{indent}self.tmp.cleanup()"
)
chunk = chunk[:m.start()] + replacement + chunk[m.end():]
text = text[:start] + chunk + text[end:]
runner.write_text(text, encoding="utf-8")

verify = runner.read_text(encoding="utf-8")
if "con.close()" not in verify:
    shutil.copy2(backup, runner)
    raise RuntimeError("Fixture patch verification failed; runner restored.")

print("FIXTURE_CONNECTION_CLOSE=PATCHED")

result = subprocess.run(
    [sys.executable, str(runner)],
    cwd=str(root), capture_output=True, text=True, timeout=360
)
print(result.stdout[-12000:])
if result.stderr:
    print("STDERR:")
    print(result.stderr[-5000:])

if result.returncode:
    print("STAGE16G9=FAILED")
    print("G5 runner should have rolled back application changes.")
    raise SystemExit(result.returncode)

print("STAGE16G9=PASS")
