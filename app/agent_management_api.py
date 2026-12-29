from __future__ import annotations

import inspect
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.agent_task_store import AgentTaskStore, TaskNotFound, TaskStoreError
from app.task_lifecycle import TaskLifecycleError, TaskLifecycleManager
from app.execution_recovery import inspect_legacy_execution_recovery


class CancelTaskIn(BaseModel):
    reason: str = Field(default="Cancelled from the local agent dashboard.", min_length=1, max_length=1500)


def create_agent_management_router(
    store: AgentTaskStore,
    lifecycle: TaskLifecycleManager,
    owner_resolver: Callable[[Request], str | None | Any],
    legacy_db_path: str | Path | None = None,
    scheduler: Any | None = None,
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

    @router.post("/recovery/agent")
    async def recover_agent_tasks(
        max_running_seconds: float = Query(default=900, gt=0, le=604800),
        limit: int = Query(default=100, ge=1, le=500),
        owner: str = Depends(require_owner),
    ):
        del owner
        try:
            return lifecycle.recover_stale_tasks(
                max_running_seconds=max_running_seconds,
                limit=limit,
            )
        except TaskLifecycleError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(503, "Agent recovery failed.") from exc
    @router.get("/recovery/legacy")
    async def legacy_recovery(
        limit: int = Query(default=100, ge=1, le=500),
        owner: str = Depends(require_owner),
    ):
        del owner
        if legacy_db_path is None:
            raise HTTPException(503, "Legacy recovery inspection is not configured.")
        try:
            return inspect_legacy_execution_recovery(legacy_db_path, limit=limit)
        except FileNotFoundError as exc:
            raise HTTPException(503, "Legacy recovery database is unavailable.") from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(503, "Legacy recovery inspection failed.") from exc
        except Exception as exc:
            raise HTTPException(503, "Legacy recovery inspection failed.") from exc

    @router.post("/scheduler/run-once")
    async def run_agent_scheduler_once(
        batch_size: int = Query(default=10, ge=1, le=25),
        owner: str = Depends(require_owner),
    ):
        del owner
        if scheduler is None:
            raise HTTPException(503, "Manual task scheduler is not configured.")
        try:
            return scheduler.run_once(batch_size=batch_size)
        except Exception as exc:
            raise HTTPException(503, "Manual task scheduler failed.") from exc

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
        scheduler_orchestrator = getattr(scheduler, "orchestrator", None)
        return {
            "runtime": "local",
            "executor_configured": getattr(scheduler_orchestrator, "executor", None) is not None,
            "scheduler_configured": scheduler is not None,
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
