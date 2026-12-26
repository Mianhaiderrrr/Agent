from pathlib import Path
root = Path.cwd()
for name in ("app/main.py", "app/protected_change_service.py", "app/permission_engine.py"):
    p = root / name
    print(f"\n===== {name} =====")
    lines = p.read_text(encoding="utf-8-sig").splitlines()
    terms = ("authorize", "approval", "execute_approved_change", "protected")
    hits = [i for i, line in enumerate(lines) if any(t in line.lower() for t in terms)]
    shown = set()
    for i in hits:
        for j in range(max(0, i-3), min(len(lines), i+5)):
            if j not in shown:
                print(f"{j+1}: {lines[j]}")
                shown.add(j)
