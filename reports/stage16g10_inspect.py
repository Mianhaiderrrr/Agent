from pathlib import Path

p = Path(r"C:\CreatorStudioAI\agent\reports\run_stage16g5.py")
lines = p.read_text(encoding="utf-8-sig").splitlines()

for i, line in enumerate(lines):
    if "class ExistingApprovalBridgeTests" in line or "def setUp" in line or "def tearDown" in line or "self.tmp.cleanup" in line or "sqlite3.connect" in line:
        a, b = max(0, i-4), min(len(lines), i+10)
        print(f"\n--- LINES {a+1}-{b} ---")
        for j in range(a, b):
            print(f"{j+1}: {lines[j]}")

print("\nSTAGE16G10_INSPECTION=PASS")
