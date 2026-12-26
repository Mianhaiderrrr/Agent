import ast,sys
from pathlib import Path

root=Path(sys.argv[1])
bridge=root/"app/agent_approval_bridge.py"
tests=root/"tests/test_agent_approval_bridge.py"

for path in (bridge,tests):
    src=path.read_text(encoding="utf-8-sig")
    tree=ast.parse(src)
    print("\n===== "+str(path.name)+" =====")

    if path == bridge:
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="AgentApprovalBridge")
        node=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=="validate")
        start=max(1,node.lineno-8)
        end=min(len(src.splitlines()),node.end_lineno+8)
    else:
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="ApprovalBridgeTests")
        setup=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=="setUp")
        start=max(1,setup.lineno-8)
        end=min(len(src.splitlines()),setup.end_lineno+8)

    lines=src.splitlines()
    for i in range(start,end+1):
        print(f"{i}: {lines[i-1]}")
