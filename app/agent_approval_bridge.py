from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any

from app.agent_policy import (
    AgentPolicyError,
    validate_approval_actor,
    validate_approval_reference,
)


class AgentApprovalBridgeError(RuntimeError):
    pass


class AgentApprovalBridge:
    """
    Read-only validation bridge for legacy CreatorStudio approvals.

    This module never approves, consumes, or executes a legacy task.
    It verifies existing approval records before the orchestrator
    is allowed to change an agent task's approval state.
    """

    REQUIRED_ACTIONS = {
        "project_search": (
            "project_search_execution_authorization",
            "approved_for_read_only_execution",
        ),
        "project_analysis": (
            "project_analysis_execution_authorization",
            "approved_for_read_only_execution",
        ),
        "testing": (
            "testing_execution_authorization",
            "approved_for_test_execution",
        ),
        "file_change": (
            "file_change_execution_authorization",
            "approved_for_file_change_execution",
        ),
    }

    def __init__(self, connection_factory):
        if not callable(connection_factory):
            raise AgentApprovalBridgeError("A database connection factory is required.")
        self._connection_factory = connection_factory

    @staticmethod
    def _payload(value: Any) -> dict:
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            try:
                result = json.loads(value)
            except (TypeError, ValueError):
                raise AgentApprovalBridgeError("Invalid approval payload.") from None
            if isinstance(result, dict):
                return result
        raise AgentApprovalBridgeError("Invalid approval payload.")

    @staticmethod
    def _row_value(row, key):
        try:
            return row[key]
        except (KeyError, IndexError, TypeError):
            return None

    def _validate_protected_change(self, con, execution_payload, decision_status=None):
        protected_id = execution_payload.get("protected_change_approval_id")
        staged_hash = execution_payload.get("staged_payload_sha256")

        if not isinstance(protected_id, str) or not protected_id.strip():
            raise AgentApprovalBridgeError("Protected change approval reference is missing.")

        if (
            not isinstance(staged_hash, str)
            or re.fullmatch(r"[0-9a-fA-F]{64}", staged_hash) is None
        ):
            raise AgentApprovalBridgeError("Protected change payload hash is invalid.")

        protected_row = con.execute(
            "SELECT * FROM approvals WHERE id = ?",
            (protected_id,),
        ).fetchone()

        if protected_row is None:
            raise AgentApprovalBridgeError("Protected change approval not found.")

        expected_protected_status = (
            "rejected" if decision_status == "rejected" else "pending"
        )
        if (
            self._row_value(protected_row, "action") != "protected_file_change"
            or self._row_value(protected_row, "status") != expected_protected_status
        ):
            raise AgentApprovalBridgeError("Protected change approval binding mismatch.")

        raw_payload = self._row_value(protected_row, "payload")
        if not isinstance(raw_payload, str):
            raise AgentApprovalBridgeError("Protected change payload is unavailable.")

        actual_hash = hashlib.sha256(raw_payload.encode("utf-8")).hexdigest()
        if actual_hash.lower() != staged_hash.lower():
            raise AgentApprovalBridgeError("Protected change payload hash mismatch.")

        protected_payload = self._payload(raw_payload)
        path = protected_payload.get("path")
        content = protected_payload.get("content")
        original_hash = protected_payload.get("original_sha256")

        if (
            not isinstance(path, str) or not path.strip()
            or not isinstance(content, str)
            or not isinstance(original_hash, str)
        ):
            raise AgentApprovalBridgeError("Protected change payload is incomplete.")

    def _validate_agent_task_decision(
        self,
        task: Any,
        approver_id: str,
        approval_id: str,
        *,
        decision_status: str | None,
    ) -> bool:
        """Bind an agent task to its exact legacy execution approval."""
        if not isinstance(task, dict):
            raise AgentApprovalBridgeError("Agent task record is invalid.")

        agent_id = task.get("agent_id")
        category = task.get("category")
        payload = task.get("payload")
        if not isinstance(payload, dict):
            raise AgentApprovalBridgeError("Agent task payload is invalid.")

        legacy_task_id = payload.get("legacy_task_id")
        if not isinstance(legacy_task_id, str) or not legacy_task_id.strip():
            raise AgentApprovalBridgeError(
                "Agent task is missing its legacy task reference."
            )

        try:
            validate_approval_reference(
                approval_id, task.get("approval_id") or ""
            )
        except AgentPolicyError as exc:
            raise AgentApprovalBridgeError(str(exc)) from None

        return self.validate(
            agent_id=agent_id,
            approver_id=approver_id,
            approval_id=approval_id,
            category=category,
            legacy_task_id=legacy_task_id,
            decision_status=decision_status,
        )

    def validate_agent_task_approval(
        self,
        task: Any,
        approver_id: str,
        approval_id: str,
    ) -> bool:
        """Validate an approved legacy decision for an agent task."""
        return self._validate_agent_task_decision(
            task, approver_id, approval_id, decision_status=None
        )

    def validate_agent_task_rejection(
        self,
        task: Any,
        approver_id: str,
        approval_id: str,
    ) -> bool:
        """Validate an explicitly rejected legacy decision for an agent task."""
        return self._validate_agent_task_decision(
            task, approver_id, approval_id, decision_status="rejected"
        )

    def validate(
        self,
        *,
        agent_id: str,
        approver_id: str,
        approval_id: str,
        category: str,
        legacy_task_id: str,
        decision_status: str | None = None,
    ) -> bool:
        try:
            validate_approval_actor(agent_id, approver_id)
        except AgentPolicyError as exc:
            raise AgentApprovalBridgeError(str(exc)) from None

        if category not in self.REQUIRED_ACTIONS:
            raise AgentApprovalBridgeError("Unsupported approval category.")

        if not isinstance(legacy_task_id, str) or not legacy_task_id.strip():
            raise AgentApprovalBridgeError("Legacy task reference is required.")

        if not isinstance(approval_id, str) or not approval_id.strip():
            raise AgentApprovalBridgeError("Approval reference is required.")

        expected_action, expected_status = self.REQUIRED_ACTIONS[category]
        if decision_status is not None:
            if decision_status not in {expected_status, "rejected"}:
                raise AgentApprovalBridgeError("Unsupported approval decision status.")
            expected_status = decision_status

        con = self._connection_factory()
        try:
            con.row_factory = sqlite3.Row
            row = con.execute(
                "SELECT * FROM approvals WHERE id = ?",
                (approval_id,),
            ).fetchone()

            if row is None:
                raise AgentApprovalBridgeError("Approval record not found.")

            action = self._row_value(row, "action")
            status = self._row_value(row, "status")

            if action != expected_action or status != expected_status:
                raise AgentApprovalBridgeError("Approval action or status mismatch.")

            payload = self._payload(self._row_value(row, "payload"))
            if str(payload.get("task_id", "")) != legacy_task_id:
                raise AgentApprovalBridgeError("Approval task reference mismatch.")

            if category != "file_change" and payload.get("category") != category:
                raise AgentApprovalBridgeError("Approval payload category mismatch.")

            task = con.execute(
                "SELECT * FROM tasks WHERE id = ?",
                (legacy_task_id,),
            ).fetchone()

            if task is None:
                raise AgentApprovalBridgeError("Legacy task not found.")

            expected_task_status = (
                "rejected" if decision_status == "rejected"
                else "ready_for_execution"
            )
            if self._row_value(task, "status") != expected_task_status:
                raise AgentApprovalBridgeError(
                    "Legacy task status does not match the approval decision."
                )

            detail = self._row_value(task, "detail")
            if not isinstance(detail, str):
                raise AgentApprovalBridgeError("Legacy task plan is unavailable.")

            expected_hash = hashlib.sha256(detail.encode("utf-8")).hexdigest()
            stored_hash = payload.get("plan_sha256")

            if not isinstance(stored_hash, str) or stored_hash != expected_hash:
                raise AgentApprovalBridgeError("Approval plan hash mismatch.")

            try:
                plan = json.loads(detail)
            except (TypeError, ValueError):
                raise AgentApprovalBridgeError("Legacy task plan is invalid.") from None

            if not isinstance(plan, dict):
                raise AgentApprovalBridgeError("Legacy task plan is invalid.")

            if plan.get("category") != category:
                raise AgentApprovalBridgeError("Legacy task category mismatch.")

            if category == "file_change":
                self._validate_protected_change(
                    con, payload, decision_status=decision_status
                )

            return True

        except sqlite3.Error as exc:
            raise AgentApprovalBridgeError("Approval database validation failed.") from exc
        finally:
            con.close()
