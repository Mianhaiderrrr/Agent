from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.agent_task_store import AgentTaskStore, TaskNotFound, TaskStoreError
from app.task_lifecycle import TaskLifecycleError, TaskLifecycleManager


class CancelTaskIn(BaseModel):
    reason: str = Field(default="Cancelled from the local agent dashboard.", min_length=1, max_length=1500)


def create_agent_management_router(
    store: AgentTaskStore,
    lifecycle: TaskLifecycleManager,
    owner_resolver: Callable[[Request], str | None | Any],
) -> APIRouter:
    """Create a local-owner-only management API for inspecting and cancelling tasks."""
    if not isinstance(store, AgentTaskStore):
        raise ValueError("A trusted AgentTaskStore is required.")
    if not isinstance(lifecycle, TaskLifecycleManager):
        raise ValueError("A trusted TaskLifecycleManager is required.")
    if not callable(owner_resolver):
        raise ValueError("A trusted local owner resolver is required.")

    router = APIRouter(prefix="/api/agent-management", tags=["agent-management"])

    async def require_owner(request: Request) -> str:
        try:
            owner = owner_resolver(request)
            if inspect.isawaitable(owner):
                owner = await owner
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(401, "Local owner authentication required.") from exc
        if not isinstance(owner, str) or not owner.strip():
            raise HTTPException(401, "Local owner authentication required.")
        return owner.strip()

    @router.get("/overview")
    async def overview(owner: str = Depends(require_owner)):
        del owner
        counts = {status: 0 for status in (
            "queued", "awaiting_approval", "running", "succeeded", "failed", "cancelled"
        )}
        try:
            tasks = store.list_tasks(limit=500)
        except TaskStoreError as exc:
            raise HTTPException(503, "Agent task store is unavailable.") from exc
        for task in tasks:
            status = task.get("status")
            if status in counts:
                counts[status] += 1
        return {
            "runtime": "local",
            "executor_configured": False,
            "scheduler_configured": False,
            "automatic_recovery": False,
            "task_counts": counts,
            "total_tasks": len(tasks),
        }

    @router.get("/tasks")
    async def list_managed_tasks(
        status: str | None = Query(default=None, max_length=40),
        limit: int = Query(default=100, ge=1, le=200),
        owner: str = Depends(require_owner),
    ):
        del owner
        try:
            return store.list_tasks(status=status, limit=limit)
        except TaskStoreError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/tasks/{task_id}/cancel")
    async def cancel_managed_task(
        task_id: str,
        body: CancelTaskIn,
        owner: str = Depends(require_owner),
    ):
        del owner
        try:
            return lifecycle.cancel_pending_task(task_id, reason=body.reason)
        except TaskNotFound as exc:
            raise HTTPException(404, "Agent task not found.") from exc
        except TaskLifecycleError as exc:
            if "not found" in str(exc).casefold():
                raise HTTPException(404, "Agent task not found.") from exc
            raise HTTPException(409, str(exc)) from exc

    return router
