"""Local SQLite task store prototype for the Paperclip-inspired orchestrator.

This module is intentionally standalone. It does not dispatch executors,
grant permissions, approve tasks, or modify existing CreatorStudio modules.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from app.agent_policy import (
    AgentPolicyError,
    classify_agent_task,
    validate_approval_actor,
    validate_approval_reference,
    validate_result_payload,
    validate_task_payload,
)

STATUSES = frozenset({
    "queued", "awaiting_approval", "running",
    "succeeded", "failed", "cancelled",
})
TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
ALLOWED_TRANSITIONS = {
    "queued": frozenset({"awaiting_approval", "running", "cancelled"}),
    "awaiting_approval": frozenset({"queued", "cancelled"}),
    "running": frozenset({"succeeded", "failed", "cancelled"}),
    "succeeded": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}


class TaskStoreError(Exception):
    pass


class TaskNotFound(TaskStoreError):
    pass


class InvalidTaskTransition(TaskStoreError):
    pass


class AgentTaskStore:
    """SQLite-backed task metadata store with atomic conditional transitions."""

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        self._init_lock = threading.Lock()
        self._initialize()

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(
            self.database_path,
            timeout=10,
            isolation_level=None,
        )
        try:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA busy_timeout=10000")
            con.execute("PRAGMA foreign_keys=ON")
            yield con
        finally:
            con.close()

    def _initialize(self) -> None:
        with self._init_lock:
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as con:
                con.execute("PRAGMA journal_mode=WAL")
                con.execute("""
                    CREATE TABLE IF NOT EXISTS agent_tasks (
                        task_id TEXT PRIMARY KEY,
                        agent_id TEXT NOT NULL,
                        category TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        status TEXT NOT NULL,
                        approval_id TEXT,
                        result_json TEXT,
                        error TEXT,
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL,
                        claimed_at REAL,
                        version INTEGER NOT NULL DEFAULT 0,
                        CHECK(status IN (
                            'queued', 'awaiting_approval', 'running',
                            'succeeded', 'failed', 'cancelled'
                        ))
                    )
                """)
                columns = {
                    row["name"]
                    for row in con.execute("PRAGMA table_info(agent_tasks)")
                }
                if "approved_by" not in columns:
                    con.execute(
                        "ALTER TABLE agent_tasks ADD COLUMN approved_by TEXT"
                    )

                con.execute("""
                    CREATE INDEX IF NOT EXISTS idx_agent_tasks_status_created
                    ON agent_tasks(status, created_at)
                """)
                con.execute("""
                    CREATE INDEX IF NOT EXISTS idx_agent_tasks_agent_created
                    ON agent_tasks(agent_id, created_at)
                """)
                con.execute("""
                    CREATE INDEX IF NOT EXISTS idx_agent_tasks_queued_oldest
                    ON agent_tasks(created_at, task_id)
                    WHERE status = 'queued'
                """)
                con.execute("""
                    CREATE INDEX IF NOT EXISTS idx_agent_tasks_running_claimed
                    ON agent_tasks(claimed_at, task_id)
                    WHERE status = 'running' AND claimed_at IS NOT NULL
                """)

    @staticmethod
    def _json(value: Any) -> str:
        try:
            return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError, RecursionError) as exc:
            raise TaskStoreError("Task data must be JSON serializable.") from exc

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["payload"] = json.loads(item.pop("payload_json"))
        result = item.pop("result_json")
        item["result"] = json.loads(result) if result is not None else None
        return item

    def create_task(
        self,
        agent_id: str,
        category: str,
        payload: dict[str, Any],
        *,
        awaiting_approval: bool = False,
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise TaskStoreError("agent_id is required.")
        if not isinstance(category, str) or not category.strip():
            raise TaskStoreError("category is required.")
        if len(agent_id.strip()) > 200:
            raise TaskStoreError("agent_id exceeds 200 characters.")
        if len(category.strip()) > 80:
            raise TaskStoreError("category exceeds 80 characters.")
        if not isinstance(awaiting_approval, bool):
            raise TaskStoreError("awaiting_approval must be a boolean.")
        try:
            policy = classify_agent_task(category)
            validate_task_payload(payload)
        except AgentPolicyError as exc:
            raise TaskStoreError(str(exc)) from exc
        category = policy["category"]
        if policy["approval_required"] and not awaiting_approval:
            raise TaskStoreError(
                "This task category must remain awaiting approval before execution."
            )
        if awaiting_approval:
            if (
                not isinstance(approval_id, str)
                or not approval_id.strip()
                or len(approval_id.strip()) > 200
            ):
                raise TaskStoreError(
                    "A valid approval reference of at most 200 characters is required."
                )
            approval_id = approval_id.strip()
        elif approval_id is not None:
            raise TaskStoreError("Approval reference is only valid while awaiting approval.")

        now = time.time()
        task_id = uuid.uuid4().hex
        status = "awaiting_approval" if awaiting_approval else "queued"

        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("""
                INSERT INTO agent_tasks (
                    task_id, agent_id, category, payload_json, status,
                    approval_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                task_id, agent_id.strip(), category.strip(),
                self._json(payload), status, approval_id, now, now,
            ))
            row = con.execute(
                "SELECT * FROM agent_tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            con.commit()
        return self._decode(row)

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM agent_tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        if row is None:
            raise TaskNotFound("Task not found.")
        return self._decode(row)

    def list_tasks(
        self,
        *,
        agent_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or not 1 <= limit <= 500:
            raise TaskStoreError("limit must be between 1 and 500.")
        if status is not None and status not in STATUSES:
            raise TaskStoreError("Unknown task status.")

        clauses, values = [], []
        if agent_id is not None:
            clauses.append("agent_id = ?")
            values.append(agent_id)
        if status is not None:
            clauses.append("status = ?")
            values.append(status)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""

        with self._connect() as con:
            rows = con.execute(
                f"SELECT * FROM agent_tasks{where} ORDER BY created_at DESC LIMIT ?",
                (*values, limit),
            ).fetchall()
        return [self._decode(row) for row in rows]

    def count_tasks(
        self, *, agent_id: str | None = None, status: str | None = None
    ) -> int:
        """Return an exact task count without loading task payloads into memory."""
        if status is not None and status not in STATUSES:
            raise TaskStoreError("Unknown task status.")
        if agent_id is not None and not isinstance(agent_id, str):
            raise TaskStoreError("agent_id must be a string.")
        clauses, values = [], []
        if agent_id is not None:
            clauses.append("agent_id = ?")
            values.append(agent_id)
        if status is not None:
            clauses.append("status = ?")
            values.append(status)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connect() as con:
            row = con.execute(
                f"SELECT COUNT(*) AS task_count FROM agent_tasks{where}", values
            ).fetchone()
        return int(row["task_count"])

    def list_queued_tasks_oldest_first(self, *, limit: int = 500) -> list[dict[str, Any]]:
        """Return the oldest queued tasks without a newest-first window hiding them."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise TaskStoreError("limit must be an integer between 1 and 500.")
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM agent_tasks WHERE status = 'queued' "
                "ORDER BY created_at ASC, task_id ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._decode(row) for row in rows]

    def transition(
        self,
        task_id: str,
        expected_status: str,
        new_status: str,
        *,
        approval_id: str | None = None,
        approved_by: str | None = None,
        result: Any = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        if expected_status not in STATUSES or new_status not in STATUSES:
            raise InvalidTaskTransition("Unknown task status.")
        if new_status not in ALLOWED_TRANSITIONS[expected_status]:
            raise InvalidTaskTransition(
                f"Transition {expected_status} -> {new_status} is not allowed."
            )
        if new_status == "running" and expected_status == "awaiting_approval":
            raise InvalidTaskTransition(
                "Approval completion must be validated by the permission layer first."
            )
        if new_status == "queued" and expected_status == "awaiting_approval":
            if not isinstance(approval_id, str) or not approval_id.strip():
                raise InvalidTaskTransition("Validated approval reference is required.")
            if not isinstance(approved_by, str) or not approved_by.strip():
                raise InvalidTaskTransition("Approver identity is required.")
            if len(approval_id.strip()) > 200 or len(approved_by.strip()) > 200:
                raise InvalidTaskTransition("Approval identity or reference is too long.")
        elif approval_id is not None or approved_by is not None:
            raise InvalidTaskTransition(
                "Approval identity and reference are only valid when releasing an approval hold."
            )
        if result is not None:
            try:
                validate_result_payload(result)
            except AgentPolicyError as exc:
                raise TaskStoreError(str(exc)) from exc
        if new_status == "succeeded" and result is None:
            result_json = None
        else:
            result_json = self._json(result) if result is not None else None

        now = time.time()
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if expected_status == "awaiting_approval" and new_status == "queued":
                held = con.execute(
                    "SELECT agent_id, approval_id FROM agent_tasks "
                    "WHERE task_id = ? AND status = ?",
                    (task_id, expected_status),
                ).fetchone()
                if held is None:
                    con.rollback()
                    raise InvalidTaskTransition(
                        "Task status changed or expected status did not match."
                    )
                try:
                    validate_approval_reference(
                        approval_id, held["approval_id"] or ""
                    )
                    validate_approval_actor(held["agent_id"], approved_by)
                except AgentPolicyError as exc:
                    con.rollback()
                    raise InvalidTaskTransition(str(exc)) from exc
            cursor = con.execute("""
                UPDATE agent_tasks
                SET status = ?,
                    approval_id = CASE WHEN ? IS NULL THEN approval_id ELSE ? END,
                    approved_by = CASE WHEN ? IS NULL THEN approved_by ELSE ? END,
                    result_json = ?,
                    error = ?,
                    claimed_at = CASE WHEN ? = 'running' THEN ? ELSE claimed_at END,
                    updated_at = ?,
                    version = version + 1
                WHERE task_id = ? AND status = ?
            """, (
                new_status, approval_id, approval_id,
                approved_by, approved_by, result_json,
                error[:2000] if isinstance(error, str) else None,
                new_status, now, now, task_id, expected_status,
            ))
            if cursor.rowcount != 1:
                con.rollback()
                exists = con.execute(
                    "SELECT 1 FROM agent_tasks WHERE task_id = ?", (task_id,)
                ).fetchone()
                if exists is None:
                    raise TaskNotFound("Task not found.")
                raise InvalidTaskTransition(
                    "Task status changed or expected status did not match."
                )
            row = con.execute(
                "SELECT * FROM agent_tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            con.commit()
        return self._decode(row)

    def fail_stale_running_tasks(
        self, cutoff: float, *, limit: int = 100, now: float | None = None
    ) -> list[str]:
        """Atomically fail stale running tasks without replaying side effects."""
        import math

        if isinstance(cutoff, bool) or not isinstance(cutoff, (int, float)):
            raise TaskStoreError("cutoff must be a finite timestamp.")
        if not math.isfinite(float(cutoff)):
            raise TaskStoreError("cutoff must be a finite timestamp.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise TaskStoreError("limit must be an integer between 1 and 500.")
        current_time = time.time() if now is None else now
        if (
            isinstance(current_time, bool)
            or not isinstance(current_time, (int, float))
            or not math.isfinite(float(current_time))
        ):
            raise TaskStoreError("now must be a finite timestamp.")

        reason = (
            "Task marked failed by stale-task recovery; automatic replay is disabled."
        )
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            rows = con.execute(
                "SELECT task_id FROM agent_tasks "
                "WHERE status = 'running' AND claimed_at IS NOT NULL "
                "AND claimed_at <= ? "
                "ORDER BY claimed_at ASC, task_id ASC LIMIT ?",
                (float(cutoff), limit),
            ).fetchall()
            task_ids = [row["task_id"] for row in rows]
            if task_ids:
                placeholders = ",".join("?" for _ in task_ids)
                con.execute(
                    "UPDATE agent_tasks SET status = 'failed', error = ?, "
                    "updated_at = ?, version = version + 1 "
                    f"WHERE status = 'running' AND task_id IN ({placeholders})",
                    (reason, float(current_time), *task_ids),
                )
            con.commit()
        return task_ids

    def claim_next(self) -> dict[str, Any] | None:
        """Atomically claim one queued task; does not execute it."""
        now = time.time()
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("""
                SELECT task_id FROM agent_tasks
                WHERE status = 'queued'
                ORDER BY created_at ASC
                LIMIT 1
            """).fetchone()
            if row is None:
                con.commit()
                return None
            cursor = con.execute("""
                UPDATE agent_tasks
                SET status = 'running', claimed_at = ?,
                    updated_at = ?, version = version + 1
                WHERE task_id = ? AND status = 'queued'
            """, (now, now, row["task_id"]))
            if cursor.rowcount != 1:
                con.rollback()
                return None
            claimed = con.execute(
                "SELECT * FROM agent_tasks WHERE task_id = ?",
                (row["task_id"],),
            ).fetchone()
            con.commit()
        return self._decode(claimed)

