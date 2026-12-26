from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
targets = {
    "app/testing_executor.py": [
        "def init", "def execute_testing", "authorize_existing_approval"
    ],
    "app/permission_engine.py": [
        "def init_permission_db", "CREATE TABLE IF NOT EXISTS permission_audit"
    ],
    "tests/test_testing_executor.py": [
        "def setUp", "def tearDown", "init_permission"
    ],
    "tests/test_project_analysis_executor.py": [
        "def setUp", "init_permission"
    ],
    "tests/test_task_executor.py": [
        "def setUp", "init_permission"
    ],
}

for rel, needles in targets.items():
    p = root / rel
    if not p.exists():
        print(f"\nMISSING: {rel}")
        continue
    lines = p.read_text(encoding="utf-8-sig").splitlines()
    selected = set()
    for i, line in enumerate(lines):
        if any(n in line for n in needles):
            selected.update(range(max(0, i-4), min(len(lines), i+9)))
    print(f"\n===== {rel} =====")
    last = -2
    for i in sorted(selected):
        if i > last + 1:
            print("...")
        print(f"{i+1}: {lines[i]}")
        last = i

print("\nSTAGE16G13_INSPECTION=PASS")
