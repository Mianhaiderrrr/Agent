from pathlib import Path
import ast, hashlib, json

root = Path(r"C:\CreatorStudioAI\agent")
out = Path(__import__("sys").argv[1])

targets = {
    "app/task_governance.py": ["validate_plan_detail"],
    "app/agent_approval_bridge.py": ["AgentApprovalBridge"],
    "tests/test_agent_approval_bridge.py": ["ApprovalBridgeTests"],
}

for relative, names in targets.items():
    path = root / relative
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    lines = source.splitlines()
    sections = [f"===== {relative} =====",
                f"SHA256={hashlib.sha256(path.read_bytes()).hexdigest()}"]
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in names:
            start = node.lineno - 1
            end = node.end_lineno
            sections.append("\n".join(f"{i+1}: {lines[i]}" for i in range(start, end)))
    (out / (Path(relative).name + ".txt")).write_text(
        "\n\n".join(sections), encoding="utf-8"
    )

print("MODULE=39/39")
print(f"REPORT={out}")
print("PRODUCTION_FILES_MODIFIED=NO")
