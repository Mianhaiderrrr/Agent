import ast
import hashlib
import os
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
bridge_path = root / "app" / "agent_approval_bridge.py"
test_path = root / "tests" / "test_agent_approval_bridge.py"
report = Path(sys.argv[1])
report.mkdir(parents=True, exist_ok=True)

expected_bridge = "78f4e99bcf316fa9cc9d3ac488dfd07c6ada778f387b8b320f44bcf844284742"
expected_tests = "e5ba3789c392534da0db0ec0cf39152db9e4be300bd9801d6eae8d800730a84e"

def digest(data):
    return hashlib.sha256(data).hexdigest()

original_bridge = bridge_path.read_bytes()
original_tests = test_path.read_bytes()

if digest(original_bridge) != expected_bridge:
    raise SystemExit("STOP: bridge source hash differs from inspected source.")
if digest(original_tests) != expected_tests:
    raise SystemExit("STOP: test source hash differs from inspected source.")

backup_dir = report / "backup"
backup_dir.mkdir()
shutil.copy2(bridge_path, backup_dir / bridge_path.name)
shutil.copy2(test_path, backup_dir / test_path.name)

bridge_source = r'''from __future__ import annotations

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

    def _validate_protected_change(self, con, execution_payload):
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

        if (
            self._row_value(protected_row, "action") != "protected_file_change"
            or self._row_value(protected_row, "status") != "pending"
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

    def validate(
        self,
        *,
        agent_id: str,
        approver_id: str,
        approval_id: str,
        category: str,
        legacy_task_id: str,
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

            if self._row_value(task, "status") != "ready_for_execution":
                raise AgentApprovalBridgeError("Legacy task is not approved for execution.")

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
                self._validate_protected_change(con, payload)

            return True

        except sqlite3.Error as exc:
            raise AgentApprovalBridgeError("Approval database validation failed.") from exc
        finally:
            con.close()
'''

test_source = original_tests.decode("utf-8-sig")
old_payload = 'json.dumps({"task_id": self.task_id, "plan_sha256": digest})'
new_payload = 'json.dumps({"task_id": self.task_id, "category": self.category, "plan_sha256": digest})'

if test_source.count(old_payload) != 1:
    raise RuntimeError("Expected exactly one approval fixture payload expression.")
test_source = test_source.replace(old_payload, new_payload, 1)

extra_tests = r'''
    def _prepare_file_change_approval(self, staged_hash_override=None, protected_status="pending"):
        con = sqlite3.connect(self.db)
        plan = json.loads(self.detail)
        plan["category"] = "file_change"
        detail = json.dumps(plan, separators=(",", ":"))
        con.execute(
            "UPDATE tasks SET detail=?, category=? WHERE id=?",
            (detail, "file_change", self.task_id)
        )

        protected_raw = json.dumps({
            "path": "sample.txt",
            "content": "approved content",
            "original_sha256": "a" * 64
        }, separators=(",", ":"))
        protected_hash = hashlib.sha256(protected_raw.encode("utf-8")).hexdigest()
        con.execute(
            "INSERT INTO approvals VALUES (?, ?, ?, ?)",
            (
                "protected-approval",
                "protected_file_change",
                protected_status,
                protected_raw
            )
        )

        execution_payload = {
            "task_id": self.task_id,
            "plan_sha256": hashlib.sha256(detail.encode("utf-8")).hexdigest(),
            "protected_change_approval_id": "protected-approval",
            "staged_payload_sha256": staged_hash_override or protected_hash
        }
        con.execute(
            "INSERT INTO approvals VALUES (?, ?, ?, ?)",
            (
                "file-change-execution",
                "file_change_execution_authorization",
                "approved_for_file_change_execution",
                json.dumps(execution_payload)
            )
        )
        con.commit()
        con.close()

    def test_rejects_approval_payload_category_mismatch(self):
        con = sqlite3.connect(self.db)
        con.execute(
            "UPDATE approvals SET payload=? WHERE id=?",
            (json.dumps({
                "task_id": self.task_id,
                "category": "project_analysis",
                "plan_sha256": hashlib.sha256(self.detail.encode("utf-8")).hexdigest()
            }), self.approval_id)
        )
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_accepts_bound_file_change_approval(self):
        self._prepare_file_change_approval()
        self.assertTrue(self.validate(
            approval_id="file-change-execution",
            category="file_change"
        ))

    def test_rejects_file_change_payload_hash_mismatch(self):
        self._prepare_file_change_approval("0" * 64)
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate(
                approval_id="file-change-execution",
                category="file_change"
            )

    def test_rejects_non_pending_protected_approval(self):
        self._prepare_file_change_approval(protected_status="approved")
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate(
                approval_id="file-change-execution",
                category="file_change"
            )
'''

try:
    tree = ast.parse(test_source)
    guards = [
        node for node in tree.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    ]
    if len(guards) != 1:
        raise RuntimeError("Could not uniquely identify the test module entry point.")

    lines = test_source.splitlines(keepends=True)
    insertion_offset = sum(len(line) for line in lines[:guards[0].lineno - 1])
    test_source = (
        test_source[:insertion_offset]
        + extra_tests
        + "\n"
        + test_source[insertion_offset:]
    )

    # Verify syntax and required test methods before touching either file.
    ast.parse(bridge_source)
    updated_test_tree = ast.parse(test_source)
    test_methods = {
        node.name
        for cls in updated_test_tree.body
        if isinstance(cls, ast.ClassDef) and cls.name == "ApprovalBridgeTests"
        for node in cls.body
        if isinstance(node, ast.FunctionDef)
    }
    required = {
        "test_rejects_approval_payload_category_mismatch",
        "test_accepts_bound_file_change_approval",
        "test_rejects_file_change_payload_hash_mismatch",
        "test_rejects_non_pending_protected_approval",
    }
    if not required.issubset(test_methods):
        raise RuntimeError("One or more required tests were not inserted.")

    bridge_bytes = b"\xef\xbb\xbf" + bridge_source.encode("utf-8")
    test_bytes = test_source.encode("utf-8")

    # Stage files beside their destinations, then atomically replace.
    bridge_tmp = bridge_path.with_suffix(".py.repair-tmp")
    test_tmp = test_path.with_suffix(".py.repair-tmp")
    bridge_tmp.write_bytes(bridge_bytes)
    test_tmp.write_bytes(test_bytes)
    os.replace(bridge_tmp, bridge_path)
    os.replace(test_tmp, test_path)

    # Compile both files before running tests.
    subprocess.run(
        [sys.executable, "-m", "py_compile", str(bridge_path), str(test_path)],
        cwd=root, check=True, capture_output=True, text=True
    )

    focused = subprocess.run(
        [sys.executable, "-m", "unittest", "tests/test_agent_approval_bridge.py"],
        cwd=root, capture_output=True, text=True
    )
    (report / "focused_tests.log").write_text(
        focused.stdout + "\n" + focused.stderr, encoding="utf-8"
    )
    if focused.returncode:
        raise RuntimeError("Focused Agent Approval Bridge tests failed.")

    full = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
        cwd=root, capture_output=True, text=True
    )
    (report / "full_regression.log").write_text(
        full.stdout + "\n" + full.stderr, encoding="utf-8"
    )
    if full.returncode:
        raise RuntimeError("Full regression suite failed.")

    summary = [
        "RESULT=PASS",
        "MODULE=18/26",
        "SUBMODULE=18.1",
        "PART=2",
        f"BRIDGE_SHA256={digest(bridge_path.read_bytes())}",
        f"TEST_SHA256={digest(test_path.read_bytes())}",
        "COMPILE=PASS",
        "FOCUSED_TESTS=PASS",
        "FULL_REGRESSION=PASS",
    ]
    (report / "summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary))
    print(f"REPORT={report}")

except Exception as exc:
    # Restore both original files together if any verification fails.
    bridge_path.write_bytes(original_bridge)
    test_path.write_bytes(original_tests)
    for temp in (
        bridge_path.with_suffix(".py.repair-tmp"),
        test_path.with_suffix(".py.repair-tmp"),
    ):
        if temp.exists():
            temp.unlink()
    (report / "failure.txt").write_text(
        f"{type(exc).__name__}: {exc}\n\n{traceback.format_exc()}",
        encoding="utf-8"
    )
    print("RESULT=ROLLED_BACK")
    print(f"REASON={type(exc).__name__}: {exc}")
    print(f"REPORT={report}")
    raise SystemExit(1)
