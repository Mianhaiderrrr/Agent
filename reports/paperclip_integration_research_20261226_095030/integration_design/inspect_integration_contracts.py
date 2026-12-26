import ast
import json
import re
from pathlib import Path

ROOT = Path.cwd()
TARGETS = [
    "app/permission_engine.py",
    "app/executor_registry.py",
    "app/main.py",
    "app/local_auth.py",
    "app/local_security.py",
    "app/protected_change_service.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
]

TERMS = re.compile(
    r"sqlite3|CREATE TABLE|CREATE INDEX|_connect|DB_PATH|db_path|"
    r"authorize_action|authorize_existing_approval|approval|"
    r"execute_registered|register_executor|ALLOWED_CATEGORIES|"
    r"LocalAuthenticationMiddleware|LocalBrowserSecurityMiddleware|"
    r"Depends\(|Request|BackgroundTasks|startup|shutdown|"
    r"task_id|status|_audit|audit",
    re.I,
)

result = {"files": {}, "database_contracts": [], "permission_contracts": [],
          "registry_contracts": [], "api_contracts": [], "risks_to_resolve": []}

for rel in TARGETS:
    path = ROOT / rel
    if not path.exists():
        result["files"][rel] = {"missing": True}
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source, filename=rel)

    definitions = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            segment = ast.get_source_segment(source, node) or ""
            definitions.append({
                "name": node.name,
                "kind": type(node).__name__,
                "line": node.lineno,
                "signature": segment.splitlines()[0][:240] if segment else "",
                "decorators": [
                    ast.get_source_segment(source, d) for d in node.decorator_list
                ],
            })

    selected = []
    for index, line in enumerate(lines, 1):
        if TERMS.search(line):
            selected.append({"line": index, "text": line.strip()[:260]})

    result["files"][rel] = {
        "sha256": __import__("hashlib").sha256(raw).hexdigest(),
        "line_count": len(lines),
        "definitions": definitions,
        "relevant_lines": selected,
    }

    if "permission_engine.py" in rel:
        result["permission_contracts"] = definitions
    if "executor_registry.py" in rel:
        result["registry_contracts"] = definitions
    if rel == "app/main.py":
        result["api_contracts"] = [
            item for item in definitions
            if item["kind"] in ("FunctionDef", "AsyncFunctionDef")
        ]

# Extract actual SQLite table declarations and transaction idioms.
for rel in TARGETS:
    path = ROOT / rel
    if not path.exists():
        continue
    source = path.read_text(encoding="utf-8-sig")
    for match in re.finditer(
        r"CREATE\s+(?:TABLE|INDEX).*?(?:(?:\)\s*;)|(?:;))",
        source, re.I | re.S
    ):
        result["database_contracts"].append({
            "file": rel,
            "sql": re.sub(r"\s+", " ", match.group(0)).strip()[:1600],
        })

result["risks_to_resolve"] = [
    "Confirm the existing SQLite database path and connection context before choosing a task-store database.",
    "Confirm whether current permission checks require a user session or approval record.",
    "Confirm the exact executor_registry callable signatures and return-value contracts.",
    "Confirm how application startup and shutdown are currently managed before adding a scheduler.",
    "Confirm whether task execution is synchronous and how long-running work is currently bounded.",
]

out = ROOT / "reports" / "paperclip_integration_research_20261226_095030" / "integration_design" / "contract_inspection.json"
out.write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"CONTRACT_INSPECTION={out}")
print(f"FILES_INSPECTED={sum(not v.get('missing', False) for v in result['files'].values())}")
print(f"DATABASE_DECLARATIONS={len(result['database_contracts'])}")
print(f"PERMISSION_DEFINITIONS={len(result['permission_contracts'])}")
print(f"REGISTRY_DEFINITIONS={len(result['registry_contracts'])}")
print(f"API_DEFINITIONS={len(result['api_contracts'])}")
