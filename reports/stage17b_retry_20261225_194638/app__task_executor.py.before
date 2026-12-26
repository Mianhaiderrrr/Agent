from __future__ import annotations
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

class TaskExecutionError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code

def execute_project_search(db_path, task_id, search_fn=None):
    if search_fn is None:
        from app.project_index import search_index
        search_fn = search_index

    con = sqlite3.connect(str(db_path), timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN IMMEDIATE")
        task = con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if task is None:
            raise TaskExecutionError(404, "Task not found.")
        if task["status"] != "ready_for_execution":
            raise TaskExecutionError(409, "Task is not ready or was already executed.")
        try:
            plan = json.loads(task["detail"])
        except Exception:
            raise TaskExecutionError(422, "Invalid task plan.")
        if not isinstance(plan, dict) or plan.get("category") != "project_search":
            raise TaskExecutionError(403, "Only project_search is executable.")
        from app.task_governance import validate_plan_detail, GovernanceError
        try:
            plan = validate_plan_detail(task["detail"])
        except GovernanceError as exc:
            raise TaskExecutionError(422, str(exc))
        digest = hashlib.sha256(task["detail"].encode()).hexdigest()

        approvals = con.execute(
            "SELECT * FROM approvals WHERE action=?",
            ("project_search_execution_authorization",)
        ).fetchall()
        approval = None
        for item in approvals:
            try:
                p = json.loads(item["payload"])
            except Exception:
                continue
            if p.get("task_id") == task_id:
                approval = item
                break
        if approval is None or approval["status"] != "approved_for_read_only_execution":
            raise TaskExecutionError(403, "Explicit read-only execution approval required.")
        payload = json.loads(approval["payload"])
        if payload.get("plan_sha256") != digest or payload.get("category") != "project_search":
            raise TaskExecutionError(409, "Approval does not match the current plan.")
        query = plan.get("request") or plan.get("title") or ""
        if not isinstance(query, str) or not 2 <= len(query.strip()) <= 200:
            raise TaskExecutionError(422, "Search query must be 2 to 200 characters.")


        from app.permission_engine import authorize_existing_approval
        authorize_existing_approval(
            con, "execute_project_search", "read", payload,
            approval["id"], "project_search_execution_authorization",
            "approved_for_read_only_execution",
            {"task_id": task_id, "plan_sha256": digest,
             "category": "project_search"}
        )
        claim = con.execute(
            "UPDATE tasks SET status='executing',result=? WHERE id=? AND status='ready_for_execution'",
            ("Read-only search claimed.", task_id))
        if claim.rowcount != 1:
            raise TaskExecutionError(409, "Task already claimed.")
        consume = con.execute(
            "UPDATE approvals SET status='consumed',note=? WHERE id=? AND status='approved_for_read_only_execution'",
            ("Consumed by one read-only search.", approval["id"]))
        if consume.rowcount != 1:
            raise TaskExecutionError(409, "Approval already consumed.")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    try:
        result = search_fn(db_path, query.strip())
        response = {
            "task_id": task_id, "status": "completed",
            "category": "project_search", "query": query.strip(),
            "results": str(result)[:2600],
            "execution": {"performed": True, "files_modified": False,
                          "commands_executed": False,
                          "scope": "read_only_local_project_index"}
        }
        status = "completed"
    except Exception as exc:
        response = {
            "task_id": task_id, "status": "failed",
            "error": f"{type(exc).__name__}: {exc}"[:500],
            "execution": {"performed": True, "files_modified": False,
                          "commands_executed": False}
        }
        status = "failed"

    stored = json.dumps(response, ensure_ascii=False)[:3900]
    with closing(sqlite3.connect(str(db_path), timeout=15)) as out:
        out.execute(
            "UPDATE tasks SET status=?,result=? WHERE id=? AND status='executing'",
            (status, stored, task_id))
        out.commit()
    return response
