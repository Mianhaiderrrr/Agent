import json
import sqlite3
from pathlib import Path

from app.task_governance import GovernanceError, validate_plan_detail

def inspect_legacy_execution_recovery(db_path, *, limit=100):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError("Invalid limit.")
    path = Path(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError("Database not found.")
    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        tasks = con.execute(
            "SELECT id, detail FROM tasks WHERE status='executing' ORDER BY id LIMIT ?",
            (limit,)
        ).fetchall()
        file_change_tasks = []
        for task in tasks:
            try:
                plan = validate_plan_detail(task["detail"])
            except (GovernanceError, TypeError, ValueError):
                continue
            if plan.get("category") == "file_change":
                file_change_tasks.append(task)
        approvals = con.execute(
            """SELECT id, action, status, payload FROM approvals
               WHERE action IN ('file_change_execution_authorization',
                                'protected_file_change')"""
        ).fetchall()
        task_approvals, protected = [], {}
        for row in approvals:
            try:
                data = json.loads(row["payload"])
            except (TypeError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            item = {"id": row["id"], "status": row["status"], "payload": data}
            if row["action"] == "file_change_execution_authorization":
                task_approvals.append(item)
            else:
                protected[row["id"]] = item

        records = []
        for task in file_change_tasks:
            approval = next(
                (a for a in task_approvals
                 if a["payload"].get("task_id") == task["id"]), None
            )
            protected_id = (
                approval["payload"].get("protected_change_approval_id")
                if approval else None
            )
            protected_row = protected.get(protected_id)
            records.append({
                "task_id": task["id"],
                "category": "file_change",
                "task_status": "executing",
                "task_approval_id": approval["id"] if approval else None,
                "task_approval_status": approval["status"] if approval else None,
                "protected_approval_id": protected_id,
                "protected_approval_status": protected_row["status"] if protected_row else None,
                "requires_manual_reconciliation": True,
                "automatic_retry": False,
            })
        return {
            "examined": len(file_change_tasks),
            "records": records,
            "automatic_retries": 0,
            "read_only": True,
        }
    finally:
        con.close()
