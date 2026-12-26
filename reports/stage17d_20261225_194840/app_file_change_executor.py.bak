from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing

from app.protected_change_service import execute_approved_change
from app.task_governance import validate_plan_detail, GovernanceError

class FileChangeExecutionError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code

ACTION = "file_change_execution_authorization"
PROTECTED_ACTION = "protected_file_change"
APPROVED = "approved_for_file_change_execution"


def execute_file_change(db_path, task_id, protection_manager=None,
                        change_fn=None):
    if change_fn is None:
        change_fn = execute_approved_change

    with closing(sqlite3.connect(str(db_path), timeout=20)) as con:
        con.row_factory = sqlite3.Row

        try:
            con.execute("BEGIN IMMEDIATE")

            task = con.execute(
                "SELECT * FROM tasks WHERE id=?", (task_id,)
            ).fetchone()

            if task is None:
                raise FileChangeExecutionError(404, "Task not found.")

            if task["status"] != "ready_for_execution":
                raise FileChangeExecutionError(
                    409, "Task is not ready or was already executed."
                )

            try:
                plan = validate_plan_detail(task["detail"])
            except GovernanceError as exc:
                raise FileChangeExecutionError(422, str(exc))

            if plan.get("category") != "file_change":
                raise FileChangeExecutionError(
                    403, "Only file_change tasks are permitted."
                )

            plan_hash = hashlib.sha256(
                task["detail"].encode("utf-8")
            ).hexdigest()

            rows = con.execute(
                "SELECT * FROM approvals WHERE action=?", (ACTION,)
            ).fetchall()

            task_approval = None

            for row in rows:
                try:
                    data = json.loads(row["payload"])
                except Exception:
                    continue

                if data.get("task_id") == task_id:
                    task_approval = row
                    break

            if task_approval is None or task_approval["status"] != APPROVED:
                raise FileChangeExecutionError(
                    403, "Explicit file-change execution approval required."
                )

            approval_data = json.loads(task_approval["payload"])

            if approval_data.get("plan_sha256") != plan_hash:
                raise FileChangeExecutionError(
                    409, "Approved task plan has changed."
                )

            protected_id = approval_data.get(
                "protected_change_approval_id"
            )

            if not isinstance(protected_id, str) or not protected_id:
                raise FileChangeExecutionError(
                    422, "Protected change approval reference missing."
                )

            protected = con.execute(
                "SELECT * FROM approvals WHERE id=?", (protected_id,)
            ).fetchone()

            if protected is None or protected["action"] != PROTECTED_ACTION:
                raise FileChangeExecutionError(
                    404, "Protected change approval not found."
                )

            if protected["status"] != "pending":
                raise FileChangeExecutionError(
                    409, "Protected change is no longer pending."
                )

            try:
                staged = json.loads(protected["payload"])
            except Exception:
                raise FileChangeExecutionError(
                    422, "Staged change payload is invalid."
                )

            if not isinstance(staged, dict) or not all(
                isinstance(staged.get(k), str)
                for k in ("path", "content", "original_sha256")
            ):
                raise FileChangeExecutionError(
                    422, "Staged change fields are invalid."
                )

            staged_hash = hashlib.sha256(
                protected["payload"].encode("utf-8")
            ).hexdigest()

            if approval_data.get("staged_payload_sha256") != staged_hash:
                raise FileChangeExecutionError(
                    409, "Staged content changed after approval."
                )

            # Reserve both approvals and the task in one transaction.

            from app.permission_engine import authorize_existing_approval
            task_expected = {
                "task_id": task_id,
                "plan_sha256": plan_hash,
                "protected_change_approval_id": protected_id,
                "staged_payload_sha256": staged_hash,
            }
            protected_expected = {
                "path": staged["path"],
                "content": staged["content"],
                "original_sha256": staged["original_sha256"],
            }
            authorize_existing_approval(
                con,
                "execute_file_change",
                "protected_write",
                {
                    "task_approval": task_expected,
                    "protected_approval": protected_expected,
                },
                task_approval["id"],
                ACTION,
                APPROVED,
                task_expected,
                related_approval={
                    "id": protected_id,
                    "action": PROTECTED_ACTION,
                    "status": "pending",
                    "payload": protected_expected,
                },
            )

            a = con.execute(
                """UPDATE approvals SET status=?, note=?
                   WHERE id=? AND status=?""",
                (
                    "consumed",
                    "Reserved by protected file-change executor.",
                    task_approval["id"],
                    APPROVED,
                ),
            )

            p = con.execute(
                """UPDATE approvals SET status=?, note=?
                   WHERE id=? AND status='pending'""",
                (
                    "executing",
                    "Reserved for approved task execution.",
                    protected_id,
                ),
            )

            t = con.execute(
                """UPDATE tasks SET status=?, result=?
                   WHERE id=? AND status='ready_for_execution'""",
                (
                    "executing",
                    "Protected file change reserved for execution.",
                    task_id,
                ),
            )

            if a.rowcount != 1 or p.rowcount != 1 or t.rowcount != 1:
                raise FileChangeExecutionError(
                    409, "Concurrent execution reservation failed."
                )

            con.commit()

        except Exception:
            con.rollback()
            raise

    # The existing protection service remains the only writer.
    try:
        kwargs = {}
        if protection_manager is not None:
            kwargs["protection_manager"] = protection_manager

        result = change_fn(staged, **kwargs)

        if not isinstance(result, dict) or result.get("status") != "applied":
            raise RuntimeError(
                "Protected service did not report a verified applied result."
            )

        response = {
            "task_id": task_id,
            "status": "completed",
            "protected_change_approval_id": protected_id,
            "execution": result,
            "execution_performed": True,
        }

        final_status = "completed"
        protected_status = "executed"
        note = json.dumps(result, ensure_ascii=False, default=str)[:2000]

    except Exception as exc:
        response = {
            "task_id": task_id,
            "status": "failed",
            "protected_change_approval_id": protected_id,
            "error": f"{type(exc).__name__}: {exc}"[:1500],
            "execution_performed": True,
        }

        final_status = "failed"
        protected_status = "failed"
        note = response["error"]

    stored = json.dumps(
        response, ensure_ascii=False, default=str
    )[:3900]

    with closing(sqlite3.connect(str(db_path), timeout=20)) as con:
        con.execute("BEGIN IMMEDIATE")

        updated = con.execute(
            """UPDATE tasks SET status=?, result=?
               WHERE id=? AND status='executing'""",
            (final_status, stored, task_id),
        )

        protected_update = con.execute(
            """UPDATE approvals SET status=?, note=?
               WHERE id=? AND status='executing'""",
            (protected_status, note, protected_id),
        )

        if updated.rowcount != 1 or protected_update.rowcount != 1:
            con.rollback()
            raise FileChangeExecutionError(
                409, "Execution result persistence failed."
            )

        con.commit()

    if final_status != "completed":
        raise FileChangeExecutionError(422, note)

    return response
