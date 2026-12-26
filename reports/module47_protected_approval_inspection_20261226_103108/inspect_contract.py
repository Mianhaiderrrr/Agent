import ast
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[2]
main_path = root / "app" / "main.py"
bridge_path = root / "app" / "agent_approval_bridge.py"

source = main_path.read_text(encoding="utf-8-sig")
tree = ast.parse(source)

wanted = {
    "request_file_change_execution_approval",
    "decide_file_change_execution_approval",
    "request_project_search_execution_approval",
    "request_project_analysis_execution_approval",
    "request_testing_execution_approval",
}

report = {
    "functions": {},
    "bridge": {},
    "source_hashes": {},
}

for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted:
        lines = source.splitlines()
        selected = []
        for i in range(node.lineno - 1, node.end_lineno):
            line = lines[i]
            if any(term in line.lower() for term in (
                "protected", "staged", "payload", "approval",
                "sha256", "status", "action", "category"
            )):
                selected.append(f"{i+1}: {line.strip()}")
        report["functions"][node.name] = {
            "line_start": node.lineno,
            "line_end": node.end_lineno,
            "relevant_lines": selected,
        }

bridge = bridge_path.read_text(encoding="utf-8-sig")
bridge_tree = ast.parse(bridge)
for node in bridge_tree.body:
    if isinstance(node, ast.ClassDef) and node.name == "AgentApprovalBridge":
        report["bridge"]["line_start"] = node.lineno
        report["bridge"]["line_end"] = node.end_lineno
        report["bridge"]["relevant_lines"] = [
            f"{i+1}: {bridge.splitlines()[i].strip()}"
            for i in range(node.lineno - 1, node.end_lineno)
            if any(term in bridge.splitlines()[i].lower() for term in (
                "protected", "staged", "payload", "approval",
                "sha256", "status", "action", "category"
            ))
        ]

for path in (main_path, bridge_path):
    report["source_hashes"][str(path)] = hashlib.sha256(
        path.read_bytes()
    ).hexdigest()

report_path = Path(__file__).resolve().parent / "protected_contract.json"
report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

print("MODULE=Agent Approval Bridge — Protected File-Change Contract Inspection")
print("FUNCTIONS_FOUND=" + str(len(report["functions"])))
print("BRIDGE_CLASS_FOUND=" + str(bool(report["bridge"])))
for name, data in report["functions"].items():
    print(f"\n=== {name} ({data['line_start']}-{data['line_end']}) ===")
    for line in data["relevant_lines"]:
        print(line)
print("\n=== BRIDGE ===")
for line in report["bridge"].get("relevant_lines", []):
    print(line)
print("\nCONTRACT_REPORT=" + str(report_path))
print("PRODUCTION_FILES_MODIFIED=NO")
