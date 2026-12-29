from __future__ import annotations

import math
import time
from typing import Any

from app.agent_task_store import (
    AgentTaskStore,
    InvalidTaskTransition,
    TaskNotFound,
    TaskStoreError,
)


class TaskLifecycleError(RuntimeError):
    """Raised for invalid lifecycle operations or recovery configuration."""


class TaskLifecycleManager:
    """Conservative lifecycle operations for the local agent task store.

    Recovery only marks expired running tasks failed. It never requeues or
    executes them, because an interrupted external action may have completed
    partially and cannot safely be replayed automatically.
    """

    def __init__(self, store: AgentTaskStore) -> None:
        if not isinstance(store, AgentTaskStore):
            raise TaskLifecycleError("A trusted AgentTaskStore is required.")
        self.store = store

    @staticmethod
    def _validate_age(max_running_seconds: float) -> float:
        if isinstance(max_running_seconds, bool):
            raise TaskLifecycleError("max_running_seconds must be positive and finite.")
        try:
            age = float(max_running_seconds)
        except (TypeError, ValueError) as exc:
            raise TaskLifecycleError(
                "max_running_seconds must be positive and finite."
            ) from exc
        if not math.isfinite(age) or age <= 0:
            raise TaskLifecycleError(
                "max_running_seconds must be positive and finite."
            )
        return age

    @staticmethod
    def _validate_limit(limit: int) -> int:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise TaskLifecycleError("limit must be an integer between 1 and 500.")
        return limit

    def cancel_pending_task(self, task_id: str, *, reason: str = "Cancelled by request.") -> dict[str, Any]:
        if not isinstance(task_id, str) or not task_id.strip():
            raise TaskLifecycleError("A valid task_id is required.")
        if not isinstance(reason, str) or not reason.strip():
            raise TaskLifecycleError("A cancellation reason is required.")
        task = self.store.get_task(task_id)
        status = task.get("status")
        if status not in {"queued", "awaiting_approval"}:
            raise TaskLifecycleError("Only queued or approval-waiting tasks can be cancelled.")
        try:
            return self.store.transition(
                task_id, status, "cancelled", error=reason.strip()[:1500]
            )
        except (InvalidTaskTransition, TaskNotFound) as exc:
            raise TaskLifecycleError("Task changed before cancellation could be applied.") from exc

    def recover_stale_tasks(
        self,
        *,
        max_running_seconds: float = 900,
        limit: int = 100,
        now: float | None = None,
    ) -> dict[str, Any]:
        age = self._validate_age(max_running_seconds)
        size = self._validate_limit(limit)
        current_time = time.time() if now is None else now
        if isinstance(current_time, bool) or not isinstance(current_time, (int, float)):
            raise TaskLifecycleError("now must be a finite timestamp.")
        if not math.isfinite(float(current_time)):
            raise TaskLifecycleError("now must be a finite timestamp.")

        try:
            recovered = self.store.fail_stale_running_tasks(
                float(current_time) - age,
                limit=size,
                now=float(current_time),
            )
        except TaskStoreError as exc:
            raise TaskLifecycleError("Unable to recover stale running tasks.") from exc
        except Exception as exc:
            raise TaskLifecycleError("Unable to recover stale running tasks.") from exc

        skipped: list[str] = []

        return {
            "examined": len(recovered),
            "recovered": len(recovered),
            "skipped": len(skipped),
            "recovered_task_ids": recovered,
            "skipped_task_ids": skipped,
            "automatic_retries": 0,
        }
