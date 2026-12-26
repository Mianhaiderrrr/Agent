import ast, hashlib
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
targets = [
    "app/main.py",
    "app/permission_engine.py",
    "app/executor_registry.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
]
out = []

for relative in targets:
    path = root / relative
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    out.append("\n" + "="*72 + "\n" + relative)
    out.append("SHA256=" + hashlib.sha256(raw).hexdigest())

    if relative == "app/main.py":
        tree = ast.parse(source)
        lines = source.splitlines()
        names = (
            "request_project_analysis_execution_approval",
            "decide_project_analysis_execution_approval",
            "execute_approved_project_analysis",
            "request_testing_execution_approval",
            "decide_testing_execution_approval",
            "request_file_change_execution_approval",
            "decide_file_change_execution_approval",
            "execute_approved_tests",
            "execute_approved_file_change",
        )
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in names:
                    out.append("\n### " + node.name)
                    out.extend(lines[node.lineno-1:node.end_lineno])
        for i, line in enumerate(lines):
            if any(x in line for x in (
                "TESTING_ACTION", "FILE_CHANGE_ACTION",
                "PROJECT_ANALYSIS_ACTION", "APPROVED =",
                "PROTECTED_ACTION ="
            )):
                out.append(f"\nCONSTANT line {i+1}: {line.strip()}")
    else:
        out.append(source)

report = "\n".join(out)
destination = Path(r"C:\CreatorStudioAI\agent\reports\stage16d_20261225_174433") / "stage16d_boundary.txt"
destination.write_text(report, encoding="utf-8")
print(report[:24000])
print("\nSTAGE16D_INSPECTION=PASS")
print("REPORT=" + str(destination))