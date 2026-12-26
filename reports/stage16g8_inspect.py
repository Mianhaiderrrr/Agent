from pathlib import Path

p = Path(r"C:\CreatorStudioAI\agent\reports\run_stage16g5.py")
lines = p.read_text(encoding="utf-8").splitlines()

for i, line in enumerate(lines):
    if "test_permission_executor_bridge" in line or 'cwd=str(ROOT / "tests")' in line:
        start = max(0, i - 5)
        end = min(len(lines), i + 7)
        print(f"\n--- RUNNER LINES {start+1}-{end} ---")
        for j in range(start, end):
            print(f"{j+1}: {lines[j]}")

print("\nSTAGE16G8_INSPECTION=PASS")
