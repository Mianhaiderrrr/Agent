from __future__ import annotations

import math
from typing import Any


class AgentSchedulerError(RuntimeError):
    """Raised when scheduler configuration or orchestration is invalid."""


class AgentScheduler:
    """Bounded, local scheduler for queued agent tasks.

    The scheduler delegates every execution to AgentOrchestrator.run_task.
    That method performs the atomic queued -> running transition and all
    policy/approval checks. The scheduler never calls legacy executors.
    """

    def __init__(self, orchestrator: Any) -> None:
        required = ("list_tasks", "run_task", "get_task")
        if any(not callable(getattr(orchestrator, name, None)) for name in required):
            raise AgentSchedulerError("A compatible trusted orchestrator is required.")
        self.orchestrator = orchestrator

    @staticmethod
    def _validate_batch_size(batch_size: int) -> int:
        if isinstance(batch_size, bool) or not isinstance(batch_size, int):
            raise AgentSchedulerError("batch_size must be an integer.")
        if not 1 <= batch_size <= 500:
            raise AgentSchedulerError("batch_size must be between 1 and 500.")
        return batch_size

    @staticmethod
    def _validate_interval(poll_interval_seconds: float) -> float:
        if isinstance(poll_interval_seconds, bool):
            raise AgentSchedulerError("poll interval must be a positive finite number.")
        try:
            interval = float(poll_interval_seconds)
        except (TypeError, ValueError) as exc:
            raise AgentSchedulerError(
                "poll interval must be a positive finite number."
            ) from exc
        if not math.isfinite(interval) or not 0 < interval <= 3600:
            raise AgentSchedulerError(
                "poll interval must be greater than 0 and at most 3600 seconds."
            )
        return interval

    def run_once(self, *, batch_size: int = 25) -> dict[str, Any]:
        """Process at most batch_size queued tasks, oldest first."""
        size = self._validate_batch_size(batch_size)
        oldest_first = getattr(
            self.orchestrator, "list_queued_tasks_oldest_first", None
        )
        if callable(oldest_first):
            queued = oldest_first(limit=500)
        else:
            queued = self.orchestrator.list_tasks(status="queued", limit=500)
        if not isinstance(queued, list):
            raise AgentSchedulerError("Orchestrator returned an invalid task list.")

        candidates = []
        for task in queued:
            if not isinstance(task, dict):
                continue
            task_id = task.get("task_id")
            if not isinstance(task_id, str) or not task_id.strip():
                continue
            if task.get("status") != "queued":
                continue
            try:
                created_at = float(task.get("created_at", 0))
            except (TypeError, ValueError, OverflowError):
                created_at = 0.0
            if not math.isfinite(created_at):
                created_at = 0.0
            candidates.append((created_at, task_id, task))

        candidates.sort(key=lambda item: (item[0], item[1]))
        outcomes: list[dict[str, Any]] = []
        counts = {"succeeded": 0, "failed": 0, "skipped": 0}

        for _, task_id, _ in candidates[:size]:
            try:
                result = self.orchestrator.run_task(task_id)
                status = result.get("status") if isinstance(result, dict) else None
                if status == "succeeded":
                    counts["succeeded"] += 1
                    outcomes.append({"task_id": task_id, "status": "succeeded"})
                elif status == "failed":
                    counts["failed"] += 1
                    outcomes.append({"task_id": task_id, "status": "failed"})
                else:
                    counts["skipped"] += 1
                    outcomes.append({"task_id": task_id, "status": "skipped"})
            except Exception as exc:
                try:
                    current = self.orchestrator.get_task(task_id)
                except Exception:
                    current = None
                status = current.get("status") if isinstance(current, dict) else None
                if status == "failed":
                    counts["failed"] += 1
                    outcome_status = "failed"
                else:
                    counts["skipped"] += 1
                    outcome_status = "skipped"
                outcomes.append({
                    "task_id": task_id,
                    "status": outcome_status,
                    "error_type": type(exc).__name__,
                })

        return {
            "considered": len(candidates[:size]),
            **counts,
            "tasks": outcomes,
        }

    def run_forever(
        self,
        stop_event: Any,
        *,
        poll_interval_seconds: float = 1.0,
        batch_size: int = 25,
    ) -> dict[str, int]:
        """Poll until the caller sets stop_event; no hidden daemon thread."""
        interval = self._validate_interval(poll_interval_seconds)
        size = self._validate_batch_size(batch_size)
        if not callable(getattr(stop_event, "is_set", None)) or not callable(
            getattr(stop_event, "wait", None)
        ):
            raise AgentSchedulerError("stop_event must provide is_set() and wait().")

        totals = {"cycles": 0, "succeeded": 0, "failed": 0, "skipped": 0}
        while not stop_event.is_set():
            result = self.run_once(batch_size=size)
            totals["cycles"] += 1
            for key in ("succeeded", "failed", "skipped"):
                totals[key] += result[key]
            stop_event.wait(interval)
        return totals
