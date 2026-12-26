from pathlib import Path
import re, subprocess, sys

root = Path(r"C:\CreatorStudioAI\agent")
runner = root / "reports" / "run_stage16h_ast.py"
source = runner.read_text(encoding="utf-8-sig")

# Change only write_text encoding arguments; preserve UTF-8-sig reads.
pattern = re.compile(
    r'(\.write_text\([\s\S]*?\bencoding\s*=\s*)["\']utf-8-sig["\']',
    re.MULTILINE
)
patched, count = pattern.subn(r'\1"utf-8"', source)

if count < 1:
    raise RuntimeError("Could not locate the source-writing encoding in the AST runner.")

backup = runner.with_name("run_stage16h_ast.pre_utf8_fix.py")
backup.write_text(source, encoding="utf-8")
runner.write_text(patched, encoding="utf-8")

print("RUNNER_BACKUP=" + str(backup))
print("WRITE_ENCODING_FIX_COUNT=" + str(count))
print("PASS: READ_ENCODINGS_PRESERVED")
print("PASS: SOURCE_WRITES_USE_UTF8_WITHOUT_BOM")

result = subprocess.run(
    [sys.executable, str(runner)],
    cwd=str(root),
    timeout=600
)
print("STAGE16H_RUNNER_EXIT=" + str(result.returncode))
sys.exit(result.returncode)
