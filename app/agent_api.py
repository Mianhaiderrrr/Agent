from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.agent_orchestrator import AgentOrchestrator, AgentOrchestratorError
from app.agent_policy import AgentPolicyError
from app.agent_task_store import TaskNotFound, TaskStoreError


class AgentTaskCreateIn(BaseModel):
    category: str = Field(min_length=1, max_length=80)
    payload: dict[str, Any]
    approval_id: str | None = Field(default=None, max_length=200)


class AgentDecisionIn(BaseModel):
    approval_id: str = Field(min_length=1, max_length=200)


def create_agent_router(
    orchestrator: AgentOrchestrator,
    actor_resolver: Callable[[Request], str | None | Any],
    approver_resolver: Callable[[Request], str | None | Any] | None = None,
) -> APIRouter:
    """Build an authenticated API router without coupling it to main.py.

    actor_resolver must return the authenticated human/agent principal from
    trusted server-side authentication state. Request-body identity is never
    accepted. The router fails closed when no resolver is configured.
    """
    if not isinstance(orchestrator, AgentOrchestrator):
        raise ValueError("A trusted AgentOrchestrator instance is required.")
    if not callable(actor_resolver):
        raise ValueError("A trusted actor_resolver is required.")

    router = APIRouter(prefix="/api/agent", tags=["agent"])

    async def resolve_principal(request: Request, resolver, label: str) -> str:
        try:
            actor = resolver(request)
            if inspect.isawaitable(actor):
                actor = await actor
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(401, f"{label} authentication required.") from exc
        if not isinstance(actor, str) or not actor.strip():
            raise HTTPException(401, f"{label} authentication required.")
        return actor.strip()

    async def authenticated_actor(request: Request) -> str:
        return await resolve_principal(request, actor_resolver, "Agent")

    async def authenticated_approver(request: Request) -> str:
        if approver_resolver is None:
            raise HTTPException(403, "A separate trusted human approver is not configured.")
        return await resolve_principal(request, approver_resolver, "Approver")

    def owned_task(task_id: str, actor: str) -> dict[str, Any]:
        try:
            task = orchestrator.get_task(task_id)
        except TaskNotFound as exc:
            raise HTTPException(404, "Agent task not found.") from exc
        if not isinstance(task, dict) or task.get("agent_id") != actor:
            # Do not reveal whether another principal owns this task.
            raise HTTPException(404, "Agent task not found.")
        return task

    @router.post("/tasks", status_code=201)
    async def submit_task(
        body: AgentTaskCreateIn,
        actor: str = Depends(authenticated_actor),
    ):
        try:
            return orchestrator.submit_task(
                actor, body.category, body.payload, approval_id=body.approval_id
            )
        except (AgentOrchestratorError, AgentPolicyError, TaskStoreError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.get("/tasks")
    async def list_tasks(
        status: str | None = Query(default=None, max_length=40),
        limit: int = Query(default=50, ge=1, le=200),
        actor: str = Depends(authenticated_actor),
    ):
        try:
            return orchestrator.list_tasks(
                agent_id=actor, status=status, limit=limit
            )
        except (AgentOrchestratorError, AgentPolicyError, TaskStoreError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.get("/tasks/{task_id}")
    async def get_task(
        task_id: str,
        actor: str = Depends(authenticated_actor),
    ):
        return owned_task(task_id, actor)

    @router.post("/tasks/{task_id}/approve")
    async def approve_task(
        task_id: str,
        body: AgentDecisionIn,
        actor: str = Depends(authenticated_approver),
    ):
        # Ownership is checked against the authenticated task owner separately.
        # Approval identity must come from a distinct trusted reviewer resolver.
        try:
            task = orchestrator.get_task(task_id)
        except TaskNotFound as exc:
            raise HTTPException(404, "Agent task not found.") from exc
        if not isinstance(task, dict):
            raise HTTPException(404, "Agent task not found.")
        try:
            return orchestrator.approve_task(task_id, actor, body.approval_id)
        except (AgentOrchestratorError, AgentPolicyError, TaskStoreError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/tasks/{task_id}/reject")
    async def reject_task(
        task_id: str,
        body: AgentDecisionIn,
        actor: str = Depends(authenticated_approver),
    ):
        try:
            task = orchestrator.get_task(task_id)
        except TaskNotFound as exc:
            raise HTTPException(404, "Agent task not found.") from exc
        if not isinstance(task, dict):
            raise HTTPException(404, "Agent task not found.")
        try:
            return orchestrator.reject_task(task_id, actor, body.approval_id)
        except (AgentOrchestratorError, AgentPolicyError, TaskStoreError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/tasks/{task_id}/run")
    async def run_task(
        task_id: str,
        actor: str = Depends(authenticated_actor),
    ):
        owned_task(task_id, actor)
        try:
            return orchestrator.run_task(task_id)
        except (AgentOrchestratorError, AgentPolicyError, TaskStoreError) as exc:
            raise HTTPException(409, str(exc)) from exc

    return router
