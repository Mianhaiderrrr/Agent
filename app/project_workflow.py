from __future__ import annotations

import json
import sqlite3
from typing import Any


EXECUTION_WORKFLOWS = {
    "project_search": {
        "approval_endpoint": "/api/tasks/{task_id}/execution-approval",
        "decision_endpoint": "/api/project-search-approvals/{approval_id}/decision",
        "approval_decision": "approve_read_only_execution",
        "execute_endpoint": "/api/tasks/{task_id}/execute",
        "execution_scope": "read-only project index search",
    },
    "project_analysis": {
        "approval_endpoint": "/api/tasks/{task_id}/analysis-execution-approval",
        "decision_endpoint": "/api/project-analysis-approvals/{approval_id}/decision",
        "approval_decision": "approve_read_only_execution",
        "execute_endpoint": "/api/tasks/{task_id}/execute-analysis",
        "execution_scope": "read-only project intelligence analysis",
    },
    "testing": {
        "approval_endpoint": "/api/tasks/{task_id}/testing-execution-approval",
        "decision_endpoint": "/api/testing-approvals/{approval_id}/decision",
        "approval_decision": "approve_test_execution",
        "execute_endpoint": "/api/tasks/{task_id}/execute-tests",
        "execution_scope": "fixed approved unittest allowlist",
    },
    "file_change": {
        "approval_endpoint": "/api/tasks/{task_id}/file-change-execution-approval",
        "decision_endpoint": "/api/file-change-approvals/{approval_id}/decision",
        "approval_decision": "approve_file_change_execution",
        "execute_endpoint": "/api/tasks/{task_id}/execute-file-change",
        "execution_scope": "protected change service only",
    },
}


def workflow_for_task(task: dict[str, Any], pending_approval: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(task, dict):
        raise ValueError("Task record must be an object.")
    task_id = task.get("id")
    status = task.get("status")
    if not isinstance(task_id, str) or not task_id:
        raise ValueError("Task identifier is invalid.")
    if not isinstance(status, str):
        raise ValueError("Task status is invalid.")

    try:
        plan = json.loads(task.get("detail") or "{}")
    except (TypeError, ValueError):
        plan = {}
    if not isinstance(plan, dict):
        plan = {}
    category = plan.get("category")
    config = EXECUTION_WORKFLOWS.get(category) if isinstance(category, str) else None

    result = {
        "task_id": task_id,
        "title": str(task.get("title") or plan.get("title") or "Untitled task")[:200],
        "category": category if isinstance(category, str) else "unknown",
        "status": status,
        "stage": "attention_required",
        "next_action": "Inspect this task record before proceeding.",
        "approval_endpoint": None,
        "approval_decision_endpoint": None,
        "approval_decision": None,
        "execute_endpoint": None,
        "execution_scope": None,
        "execution_performed": status in {"executing", "completed", "failed"},
    }

    if status == "queued":
        result.update(stage="manual_review", next_action="Review and approve the plan for manual work in the approval queue.")
    elif status == "approved_not_executed":
        if isinstance(pending_approval, dict):
            result.update(
                stage="awaiting_execution_approval",
                next_action="Review the separate execution approval in the approval queue.",
                pending_approval_id=pending_approval.get("id"),
                pending_approval_action=pending_approval.get("action"),
            )
        elif category == "file_change":
            result.update(stage="protected_change_setup", next_action="Prepare and review a protected change; then supply its protected approval reference.")
        elif config:
            result.update(
                stage="execution_approval",
                next_action="Request a separate category-specific execution approval.",
                approval_endpoint=config["approval_endpoint"].format(task_id=task_id),
                execution_scope=config["execution_scope"],
            )
        else:
            result.update(stage="blocked", next_action="This task category has no enabled execution workflow.")
    elif status == "ready_for_execution" and config:
        result.update(
            stage="ready_to_execute",
            next_action="Execution is available only after the separate approval was validated.",
            approval_decision_endpoint=config["decision_endpoint"],
            approval_decision=config["approval_decision"],
            execute_endpoint=config["execute_endpoint"].format(task_id=task_id),
            execution_scope=config["execution_scope"],
        )
    elif status == "executing":
        result.update(stage="executing", next_action="Execution is in progress; do not submit it again.")
    elif status == "completed":
        result.update(stage="completed", next_action="Workflow completed.")
    elif status in {"failed", "rejected", "cancelled"}:
        result.update(stage=status, next_action="Review the recorded result before creating another task.")
    else:
        result.update(stage="attention_required", next_action="No automatic transition is available for this task state.")

    return result


def list_project_workflows(db_path: str, limit: int = 100) -> list[dict[str, Any]]:
    if not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200.")
    con = sqlite3.connect(str(db_path), timeout=15)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT id,created_at,status,title,detail,result FROM tasks ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        approvals = con.execute(
            "SELECT id,action,status,payload FROM approvals WHERE status='pending' ORDER BY created_at DESC"
        ).fetchall()
    finally:
        con.close()

    pending_by_task = {}
    for approval in approvals:
        try:
            payload = json.loads(approval["payload"] or "{}")
        except (TypeError, ValueError):
            continue
        task_id = payload.get("task_id") if isinstance(payload, dict) else None
        if isinstance(task_id, str) and task_id and task_id not in pending_by_task:
            pending_by_task[task_id] = {
                "id": approval["id"], "action": approval["action"]
            }
    return [
        workflow_for_task(dict(row), pending_by_task.get(row["id"]))
        for row in rows
    ]
