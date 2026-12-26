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
    ) -> None:
        self.store = store
        self.executor = executor
        self.approval_validator = approval_validator
        self.approval_rejector = approval_rejector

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

        return self.store.transition(
            task_id,
            "awaiting_approval",
            "queued",
            approval_id=approval_id,
        )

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

        return self.store.transition(
            task_id,
            "awaiting_approval",
            "cancelled",
            approval_id=approval_id,
            error="Approval rejected.",
        )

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

        # Only approve_task can move an approval-gated task from
        # awaiting_approval to queued; execution remains a separate action.
        payload = validate_task_payload(task["payload"])
        running = self.store.transition(
            task_id, "queued", "running"
        )

        try:
            result = self.executor(task["category"], payload)
            result = validate_result_payload(result)
            return self.store.transition(
                task_id, "running", "succeeded", result=result
            )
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
            raise AgentOrchestratorError("Agent task execution failed.") from exc

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        return self.store.get_task(task_id)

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