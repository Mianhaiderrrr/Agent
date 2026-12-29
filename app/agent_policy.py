from __future__ import annotations

import json
from typing import Any


class AgentPolicyError(ValueError):
    """Raised when an agent task violates local execution policy."""


READ_CATEGORIES = frozenset({
    "project_search",
    "project_analysis",
})

APPROVAL_CATEGORIES = frozenset({
    "testing",
    "file_change",
})

BLOCKED_CATEGORIES = frozenset({
    "development",
    "general",
})

ALLOWED_CATEGORIES = (
    READ_CATEGORIES | APPROVAL_CATEGORIES | BLOCKED_CATEGORIES
)

MAX_TASK_PAYLOAD_BYTES = 64 * 1024
MAX_RESULT_PAYLOAD_BYTES = 256 * 1024
MAX_PAYLOAD_NESTING = 64
MAX_PAYLOAD_NODES = 10_000


def validate_category(category: str) -> str:
    if not isinstance(category, str):
        raise AgentPolicyError("Task category must be a string.")

    normalized = category.strip().lower()

    if not normalized or normalized not in ALLOWED_CATEGORIES:
        raise AgentPolicyError("Unknown or invalid task category.")

    return normalized


def classify_agent_task(category: str) -> dict[str, Any]:
    normalized = validate_category(category)

    if normalized in BLOCKED_CATEGORIES:
        raise AgentPolicyError("This executor category is disabled for agents.")

    if normalized in READ_CATEGORIES:
        return {
            "category": normalized,
            "permission_category": "read",
            "risk": 0,
            "approval_required": False,
            "allowed": True,
        }

    if normalized == "testing":
        return {
            "category": normalized,
            "permission_category": "local_write",
            "risk": 1,
            "approval_required": True,
            "allowed": True,
        }

    if normalized == "file_change":
        return {
            "category": normalized,
            "permission_category": "protected_write",
            "risk": 2,
            "approval_required": True,
            "allowed": True,
        }

    raise AgentPolicyError("Task category has no agent execution policy.")


def _validate_json_dictionary(
    value: Any,
    *,
    maximum_bytes: int,
    label: str,
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise AgentPolicyError(f"{label} must be a dictionary.")

    # Iterative traversal avoids Python recursion on attacker-controlled JSON
    # and bounds both nesting depth and total container nodes before encoding.
    pending = [(value, 0)]
    visited = 0
    while pending:
        item, depth = pending.pop()
        visited += 1
        if visited > MAX_PAYLOAD_NODES:
            raise AgentPolicyError(f"{label} contains too many nested values.")
        if depth > MAX_PAYLOAD_NESTING:
            raise AgentPolicyError(f"{label} exceeds the nesting limit.")

        if isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str):
                    raise AgentPolicyError(
                        f"{label} dictionary keys must be strings."
                    )
                if isinstance(child, (dict, list)):
                    pending.append((child, depth + 1))
        elif isinstance(item, list):
            for child in item:
                if isinstance(child, (dict, list)):
                    pending.append((child, depth + 1))

    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise AgentPolicyError(
            f"{label} must contain valid JSON-compatible values."
        ) from exc

    if len(encoded) > maximum_bytes:
        raise AgentPolicyError(f"{label} exceeds the size limit.")

    return value


def validate_task_payload(payload: Any) -> dict[str, Any]:
    return _validate_json_dictionary(
        payload,
        maximum_bytes=MAX_TASK_PAYLOAD_BYTES,
        label="Task payload",
    )


def validate_result_payload(result: Any) -> dict[str, Any]:
    return _validate_json_dictionary(
        result,
        maximum_bytes=MAX_RESULT_PAYLOAD_BYTES,
        label="Task result",
    )


def validate_approval_actor(agent_id: str, approver_id: str) -> bool:
    if not isinstance(agent_id, str) or not isinstance(approver_id, str):
        raise AgentPolicyError("Agent and approver identities are required.")

    agent = agent_id.strip().casefold()
    approver = approver_id.strip().casefold()

    if not agent or not approver:
        raise AgentPolicyError("Agent and approver identities cannot be empty.")

    if agent == approver:
        raise AgentPolicyError("An agent cannot approve its own task.")

    return True


def validate_approval_reference(
    supplied_approval_id: str,
    expected_approval_id: str,
) -> bool:
    if not isinstance(supplied_approval_id, str):
        raise AgentPolicyError("Approval reference is required.")

    if not isinstance(expected_approval_id, str):
        raise AgentPolicyError("Expected approval reference is invalid.")

    supplied = supplied_approval_id.strip()
    expected = expected_approval_id.strip()

    if not supplied or not expected or supplied != expected:
        raise AgentPolicyError("Approval reference does not match the task.")

    return True
