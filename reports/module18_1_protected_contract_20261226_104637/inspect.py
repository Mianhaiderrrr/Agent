import ast
import hashlib
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")

files = {
    "MAIN": root / "app" / "main.py",
    "BRIDGE": root / "app" / "agent_approval_bridge.py",
    "TESTS": root / "tests" / "test_agent_approval_bridge.py",
}

for name, path in files.items():
    print(f"\n===== {name} =====")
    if not path.exists():
        print("MISSING")
        continue

    raw = path.read_bytes()
    print("SHA256=" + hashlib.sha256(raw).hexdigest())

    source = raw.decode("utf-8-sig")
    lines = source.splitlines()

    if name == "MAIN":
        tree = ast.parse(source)
        targets = {
            "request_file_change_execution_approval",
            "decide_file_change_execution_approval",
        }

        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in targets:
                print(f"\n--- {node.name}: {node.lineno}-{node.end_lineno} ---")
                for i in range(node.lineno - 1, node.end_lineno):
                    print(f"{i+1}: {lines[i]}")

    elif name == "BRIDGE":
        print(source)

    else:
        print(source)

