from __future__ import annotations

import hashlib
import json
from typing import Any, Callable

from app.agent_policy import (
    AgentPolicyError,
    classify_agent_task,
    validate_task_payload,
    validate_result_payload,
    validate_approval_actor,
    validate_approval_reference,
)
from app.agent_task_store import (
    AgentTaskStore,
    TaskStoreError,
    TaskNotFound,
    InvalidTaskTransition,
)


class AgentOrchestratorError(RuntimeError):
    pass


class AgentOrchestrator:
    """Policy-gated orchestration over the isolated agent task store.

    The executor callback must be an application-owned adapter. It must not
    pass agent task IDs directly to legacy CreatorStudio executors.
    """

    def __init__(
        self,
        store: AgentTaskStore,
        executor: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
        approval_validator: Callable[[dict[str, Any], str, str], bool] | None = None,
        approval_rejector: Callable[[dict[str, Any], str, str], bool] | None = None,
        event_store: Any | None = None,
    ) -> None:
        self.store = store
        self.executor = executor
        self.approval_validator = approval_validator
        self.approval_rejector = approval_rejector
        self.event_store = event_store

    def _emit_event(
        self,
        task: dict[str, Any],
        event_type: str,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Best-effort telemetry; event failures never alter task outcomes."""
        if self.event_store is None:
            return
        append = getattr(self.event_store, "append", None)
        if not callable(append):
            return
        try:
            append(
                task["agent_id"],
                event_type,
                message,
                task_id=task["task_id"],
                metadata=metadata or {},
            )
        except Exception:
            pass

    @staticmethod
    def _payload_hash(payload: dict[str, Any]) -> str:
        encoded = json.dumps(
            payload, ensure_ascii=False, allow_nan=False,
            sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def submit_task(
        self,
        agent_id: str,
        category: str,
        payload: dict[str, Any],
        *,
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise AgentOrchestratorError("A valid agent identity is required.")

        policy = classify_agent_task(category)
        safe_payload = validate_task_payload(payload)

        if policy["approval_required"] and not approval_id:
            raise AgentOrchestratorError(
                "An approval reference must be created before submitting this task."
            )

        task = self.store.create_task(
            agent_id.strip(),
            policy["category"],
            safe_payload,
            awaiting_approval=bool(policy["approval_required"]),
            approval_id=approval_id,
        )
        self._emit_event(task, "task.submitted", "Agent task submitted.")
        return task

    def approve_task(
        self,
        task_id: str,
        approver_id: str,
        approval_id: str,
    ) -> dict[str, Any]:
        task = self.store.get_task(task_id)
        if not task:
            raise TaskNotFound("Agent task was not found.")

        validate_approval_actor(task["agent_id"], approver_id)
        validate_approval_reference(approval_id, task.get("approval_id") or "")

        policy = classify_agent_task(task["category"])
        if not policy["approval_required"]:
            raise AgentOrchestratorError("This task does not use approval gating.")

        if self.approval_validator is None:
            raise AgentOrchestratorError(
                "No trusted approval validator is configured."
            )

        valid = self.approval_validator(task, approver_id, approval_id)
        if valid is not True:
            raise AgentOrchestratorError("Approval validation failed.")

        approved = self.store.transition(
            task_id,
            "awaiting_approval",
            "queued",
            approval_id=approval_id,
            approved_by=approver_id.strip(),
        )
        self._emit_event(
            approved, "task.approved", "Agent task approved.",
            {"approver_id": approver_id.strip()},
        )
        return approved

    def reject_task(
        self,
        task_id: str,
        approver_id: str,
        approval_id: str,
    ) -> dict[str, Any]:
        task = self.store.get_task(task_id)
        if not task:
            raise TaskNotFound("Agent task was not found.")

        validate_approval_actor(task["agent_id"], approver_id)
        validate_approval_reference(approval_id, task.get("approval_id") or "")

        policy = classify_agent_task(task["category"])
        if not policy["approval_required"]:
            raise AgentOrchestratorError("This task does not use approval gating.")

        if self.approval_rejector is None:
            raise AgentOrchestratorError(
                "No trusted rejection validator is configured."
            )

        valid = self.approval_rejector(task, approver_id, approval_id)
        if valid is not True:
            raise AgentOrchestratorError("Rejection validation failed.")

        rejected = self.store.transition(
            task_id,
            "awaiting_approval",
            "cancelled",
            error="Approval rejected.",
        )
        self._emit_event(
            rejected, "task.rejected", "Agent task approval rejected.",
            {"reviewer_id": approver_id.strip()},
        )
        return rejected

    def run_task(self, task_id: str) -> dict[str, Any]:
        if self.executor is None:
            raise AgentOrchestratorError("No trusted executor adapter is configured.")

        task = self.store.get_task(task_id)
        if not task:
            raise TaskNotFound("Agent task was not found.")

        if task["status"] != "queued":
            raise AgentOrchestratorError("Only queued tasks can be executed.")

        policy = classify_agent_task(task["category"])
        if policy["approval_required"] and not task.get("approval_id"):
            raise AgentOrchestratorError(
                "Approval-gated tasks require a validated approval before execution."
            )

        # Revalidate the exact legacy approval at execution time.
        # Missing reviewer identity or validator always fails closed.
        if policy["approval_required"]:
            approved_by = task.get("approved_by")
            approval_id = task.get("approval_id")

            if (
                not isinstance(approved_by, str)
                or not approved_by.strip()
                or not isinstance(approval_id, str)
                or not approval_id.strip()
                or self.approval_validator is None
            ):
                raise AgentOrchestratorError(
                    "Execution requires a recorded approver and trusted approval validator."
                )

            try:
                valid = self.approval_validator(
                    task, approved_by, approval_id
                )
            except Exception as exc:
                raise AgentOrchestratorError(
                    "Execution-time approval revalidation failed."
                ) from exc

            if valid is not True:
                raise AgentOrchestratorError(
                    "Execution-time approval validation failed."
                )

        # Only validated tasks may enter the running state.
        payload = validate_task_payload(task["payload"])
        running = self.store.transition(
            task_id, "queued", "running"
        )
        self._emit_event(
            running, "task.execution_started",
            "Agent task execution started.",
        )

        try:
            result = self.executor(task["category"], payload)
            result = validate_result_payload(result)
            succeeded = self.store.transition(
                task_id, "running", "succeeded", result=result
            )
            self._emit_event(
                succeeded, "task.execution_succeeded",
                "Agent task execution succeeded.",
            )
            return succeeded
        except Exception as exc:
            try:
                self.store.transition(
                    task_id,
                    "running",
                    "failed",
                    error=f"{type(exc).__name__}: {str(exc)[:1500]}",
                )
            except Exception:
                pass
            self._emit_event(
                task, "task.execution_failed",
                "Agent task execution failed.",
                {"error_type": type(exc).__name__},
            )
            raise AgentOrchestratorError("Agent task execution failed.") from exc

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        return self.store.get_task(task_id)

    def list_queued_tasks_oldest_first(
        self, *, limit: int = 500
    ) -> list[dict[str, Any]]:
        return self.store.list_queued_tasks_oldest_first(limit=limit)

    def list_tasks(
        self,
        *,
        agent_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return self.store.list_tasks(
            agent_id=agent_id, status=status, limit=limit
        )