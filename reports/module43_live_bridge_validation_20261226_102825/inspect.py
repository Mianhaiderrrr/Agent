import sqlite3, sys, json, hashlib
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
report = Path(sys.argv[1])
db_path = root / "jarvis.sqlite3"

if not db_path.exists():
    raise SystemExit("LIVE_DATABASE_MISSING")

con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
con.row_factory = sqlite3.Row

schema = {}
for table in ("tasks", "approvals", "agent_tasks", "permission_approvals"):
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
        (table,)
    ).fetchone()
    schema[table] = row["sql"] if row else None

report.joinpath("live_schema.json").write_text(
    json.dumps(schema, indent=2), encoding="utf-8"
)

if not schema["tasks"] or not schema["approvals"]:
    con.close()
    raise SystemExit("REQUIRED_LEGACY_TABLE_MISSING")

task_columns = {
    row["name"] for row in con.execute("PRAGMA table_info(tasks)")
}
approval_columns = {
    row["name"] for row in con.execute("PRAGMA table_info(approvals)")
}

if not {"id", "status", "detail"}.issubset(task_columns):
    con.close()
    raise SystemExit("TASK_SCHEMA_CONTRACT_MISMATCH")
if not {"id", "action", "status", "payload"}.issubset(approval_columns):
    con.close()
    raise SystemExit("APPROVAL_SCHEMA_CONTRACT_MISMATCH")

# Read-only sample counts; no production records or schema are changed.
counts = {}
for table in ("tasks", "approvals"):
    counts[table] = con.execute(
        f'SELECT COUNT(*) AS n FROM "{table}"'
    ).fetchone()["n"]

con.close()

report.joinpath("live_counts.json").write_text(
    json.dumps(counts, indent=2), encoding="utf-8"
)

print("MODULE=43/43")
print("LIVE_SCHEMA=PASS")
print("TASK_CATEGORY_COLUMN=" + str("category" in task_columns))
print("TASKS_TABLE_COLUMNS=" + ",".join(sorted(task_columns)))
print("APPROVALS_TABLE_COLUMNS=" + ",".join(sorted(approval_columns)))
print("READ_ONLY_INSPECTION=PASS")
