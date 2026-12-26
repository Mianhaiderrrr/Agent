import ast, hashlib, json, pathlib, sqlite3, sys

root = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])
main_path = root/"app"/"main.py"
bridge_path = root/"app"/"agent_approval_bridge.py"

main = main_path.read_text(encoding="utf-8-sig")
bridge = bridge_path.read_text(encoding="utf-8-sig")
mt, bt = ast.parse(main), ast.parse(bridge)

wanted = {
    "approval",
    "task",
    "request_file_change_execution_approval",
    "decide_file_change_execution_approval",
    "decide_project_search_execution_approval",
    "decide_project_analysis_execution_approval",
    "decide_testing_execution_approval",
}

lines = ["MODULE=33", "=== AUTHORITATIVE SOURCE ==="]

for node in mt.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted:
        lines += [f"\n### {node.name} line={node.lineno}",
                  ast.get_source_segment(main, node)]

for node in bt.body:
    if isinstance(node, ast.ClassDef) and node.name == "AgentApprovalBridge":
        lines += ["\n=== COMPLETE BRIDGE CLASS ===",
                  ast.get_source_segment(bridge, node)]

db_path = root/"jarvis.sqlite3"
lines.append("\n=== LIVE DATABASE SCHEMA (READ ONLY) ===")
if db_path.exists():
    uri = db_path.resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        for table in ("tasks", "approvals", "agent_tasks", "permission_approvals"):
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table,)
            ).fetchone()
            if exists:
                rows = con.execute(f'PRAGMA table_info("{table}")').fetchall()
                lines.append(f"\n[{table}]")
                for row in rows:
                    lines.append(
                        f"{row[1]} | type={row[2]} | notnull={row[3]} | pk={row[5]}"
                    )
            else:
                lines.append(f"\n[{table}] NOT PRESENT")
    finally:
        con.close()
else:
    lines.append("DATABASE_FILE_NOT_FOUND")

for p in (main_path, bridge_path):
    lines.append(
        f"\nSHA256 {p.relative_to(root)} "
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}"
    )

path = report/"schema_verification.txt"
path.write_text("\n".join(lines), encoding="utf-8")
print(f"MODULE=33")
print(f"DETAIL_REPORT={path}")
print(f"DATABASE_PRESENT={db_path.exists()}")
print("DATABASE_ACCESS=READ_ONLY")
print("PRODUCTION_FILES_MODIFIED=NO")
