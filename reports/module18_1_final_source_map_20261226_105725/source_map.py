import ast, hashlib, sys
from pathlib import Path

root = Path(sys.argv[1])

for relative in (
    "app/agent_approval_bridge.py",
    "tests/test_agent_approval_bridge.py",
):
    path = root / relative
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    tree = ast.parse(source)
    lines = source.splitlines()

    print("\nFILE=" + relative)
    print("SHA256=" + hashlib.sha256(raw).hexdigest())
    print("LINES=" + str(len(lines)))

    if relative.startswith("app/"):
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                print(f"TOP_LEVEL={type(node).__name__}:{node.name}:{node.lineno}-{node.end_lineno}")
                if isinstance(node, ast.ClassDef):
                    for child in node.body:
                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            print(f"METHOD={child.name}:{child.lineno}-{child.end_lineno}")
        print("\n--- COMPLETE BRIDGE SOURCE ---")
        for i, line in enumerate(lines, 1):
            print(f"{i}: {line}")
    else:
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                print(f"TOP_LEVEL={type(node).__name__}:{node.name}:{node.lineno}-{node.end_lineno}")
                if isinstance(node, ast.ClassDef):
                    for child in node.body:
                        if isinstance(child, ast.FunctionDef):
                            print(f"METHOD={child.name}:{child.lineno}-{child.end_lineno}")
        print("\n--- COMPLETE TEST SOURCE ---")
        for i, line in enumerate(lines, 1):
            print(f"{i}: {line}")

print("\nINSPECTION_ONLY=YES")
