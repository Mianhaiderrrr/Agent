import ast, hashlib
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
targets = [
    root / "app" / "main.py",
    root / "app" / "executor_registry.py",
    root / "app" / "task_executor.py",
    root / "app" / "task_governance.py",
    root / "app" / "permission_engine.py",
    root / "app" / "file_change_executor.py",
    root / "app" / "project_analysis_executor.py",
    root / "app" / "testing_executor.py",
]

keywords = (
    "dispatch", "execute", "approve", "authorize",
    "task", "registry", "permission"
)

report = []
for path in targets:
    if not path.exists():
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source)

    report.append(f"\n===== {path.relative_to(root)} =====")
    report.append("SHA256=" + hashlib.sha256(raw).hexdigest())

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not any(k in node.name.lower() for k in keywords):
                continue
            args = [a.arg for a in node.args.args]
            report.append(
                f"FUNCTION {node.name}({', '.join(args)}) "
                f"LINES {node.lineno}-{node.end_lineno}"
            )
            excerpt_end = min(node.end_lineno, node.lineno + 11)
            for number in range(node.lineno, excerpt_end + 1):
                report.append(f"{number}: {lines[number-1][:220]}")

        elif isinstance(node, ast.ClassDef):
            if any(k in node.name.lower() for k in keywords):
                report.append(
                    f"CLASS {node.name} LINES {node.lineno}-{node.end_lineno}"
                )

output = "\n".join(report)
audit = Path(r"C:\CreatorStudioAI\agent\reports\stage16_boundary_20261225_174147")
audit.mkdir(parents=True, exist_ok=True)
(audit / "stage16_boundary_report.txt").write_text(
    output, encoding="utf-8"
)

print(output[:14000])
print("\nSTAGE16_BOUNDARY_INSPECTION=PASS")
print("REPORT=" + str(audit / "stage16_boundary_report.txt"))