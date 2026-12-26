import ast,sys
from pathlib import Path

root=Path(sys.argv[1])
items=[
    (root/"app/agent_approval_bridge.py",1,72),
    (root/"tests/test_agent_approval_bridge.py",1,115),
]
for path,start,end in items:
    lines=path.read_text(encoding="utf-8-sig").splitlines()
    print("\n===== "+str(path.name)+" =====")
    for i in range(start,min(end,len(lines))+1):
        print(f"{i}: {lines[i-1]}")
