import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

import app.main as main

for name in ["app/local_security.py", "app/main.py"]:
    p = root / name
    lines = p.read_text(encoding="utf-8").splitlines()
    print(f"\n===== {name} =====")
    if name.endswith("local_security.py"):
        print("\n".join(lines))
    else:
        for start, end in [(1, 75), (185, 260)]:
            print(f"\n--- lines {start}-{end} ---")
            print("\n".join(lines[start-1:end]))

print("\n===== TEST FILES =====")
for p in sorted((root / "tests").glob("test_*.py")):
    print(p.name)

print("\n===== MIDDLEWARE ORDER =====")
for i, item in enumerate(main.app.user_middleware):
    print(i, item.cls.__name__, item.kwargs)
