from __future__ import annotations

import json
from typing import Any


ALLOWED_CATEGORIES = {
    "project_search",
    "testing",
    "file_change",
    "project_analysis",
    "development",
    "general",
}


class GovernanceError(ValueError):
    pass


def validate_plan_detail(detail: str) -> dict[str, Any]:
    if not isinstance(detail, str) or not detail.strip():
        raise GovernanceError("Task plan is missing.")

    try:
        plan = json.loads(detail)
    except (ValueError, TypeError) as exc:
        raise GovernanceError("Task plan is not valid JSON.") from exc

    if not isinstance(plan, dict):
        raise GovernanceError("Task plan must be an object.")

    if plan.get("version") != 1 or plan.get("status") != "planned":
        raise GovernanceError("Unsupported plan version or status.")

    if plan.get("category") not in ALLOWED_CATEGORIES:
        raise GovernanceError("Unsupported task category.")

    if not isinstance(plan.get("title"), str) or not plan["title"].strip():
        raise GovernanceError("Plan title is missing.")

    if not isinstance(plan.get("request"), str) or not plan["request"].strip():
        raise GovernanceError("Plan request is missing.")

    steps = plan.get("steps")
    if (
        not isinstance(steps, list)
        or not steps
        or len(steps) > 30
        or any(not isinstance(s, str) or not s.strip() or len(s) > 1000 for s in steps)
    ):
        raise GovernanceError("Plan steps are invalid.")

    if plan.get("requires_user_approval") is not True:
        raise GovernanceError("User approval must be required.")

    execution = plan.get("execution")
    if not isinstance(execution, dict):
        raise GovernanceError("Execution safety metadata is missing.")

    for key in ("performed", "commands_executed", "files_modified"):
        if execution.get(key) is not False:
            raise GovernanceError("Plan claims execution has already occurred.")

    if plan["category"] == "file_change":
        if plan.get("requires_protected_change_approval") is not True:
            raise GovernanceError("File changes require protected-change approval.")

    return plan


def task_status_after_decision(decision: str) -> str:
    if decision == "approve_for_manual_work":
        return "approved_not_executed"
    if decision == "reject":
        return "rejected"
    raise GovernanceError("Unsupported task approval decision.")