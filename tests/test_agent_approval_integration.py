import hashlib
import json
import sqlite3
import tempfile
from contextlib import contextmanager
import unittest
from pathlib import Path

from app.agent_approval_bridge import (
    AgentApprovalBridge,
    AgentApprovalBridgeError,
)
from app.agent_orchestrator import AgentOrchestrator, AgentOrchestratorError
from app.agent_policy import AgentPolicyError
from app.agent_task_store import AgentTaskStore
from app.legacy_executor_adapter import LegacyExecutorAdapter


class OrchestratorApprovalIntegrationTests(unittest.TestCase):
    @staticmethod
    @contextmanager
    def _db_connection(path):
        """Commit test changes and always close SQLite before temp cleanup."""
        con = sqlite3.connect(path)
        try:
            yield con
        except BaseException:
            con.rollback()
            raise
        else:
            con.commit()
        finally:
            con.close()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.legacy_db = root / "legacy.sqlite3"
        self.agent_db = root / "agent.sqlite3"

        self.legacy_task_id = "legacy-testing-1"
        self.approval_id = "testing-approval-1"
        self.detail = json.dumps(
            {
                "version": 1,
                "status": "planned",
                "category": "testing",
                "title": "Run approved test suite",
                "request": "Run the fixed approved test suite",
                "steps": ["Run the approved test allowlist"],
            },
            separators=(",", ":"),
        )
        digest = hashlib.sha256(self.detail.encode("utf-8")).hexdigest()

        with self._db_connection(self.legacy_db) as con:
            con.executescript(
                """
                CREATE TABLE tasks (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    detail TEXT NOT NULL
                );
                CREATE TABLE approvals (
                    id TEXT PRIMARY KEY,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                """
            )
            con.execute(
                "INSERT INTO tasks(id,status,detail) VALUES(?,?,?)",
                (self.legacy_task_id, "ready_for_execution", self.detail),
            )
            con.execute(
                "INSERT INTO approvals(id,action,status,payload) VALUES(?,?,?,?)",
                (
                    self.approval_id,
                    "testing_execution_authorization",
                    "approved_for_test_execution",
                    json.dumps(
                        {
                            "task_id": self.legacy_task_id,
                            "category": "testing",
                            "plan_sha256": digest,
                            "scope": "approved_unittest_allowlist",
                        }
                    ),
                ),
            )

        self.store = AgentTaskStore(self.agent_db)
        self.bridge = AgentApprovalBridge(
            lambda: sqlite3.connect(str(self.legacy_db))
        )
        self.orchestrator = AgentOrchestrator(
            self.store,
            approval_validator=self.bridge.validate_agent_task_approval,
            approval_rejector=self.bridge.validate_agent_task_rejection,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _submit(self, payload=None, approval_id=None):
        return self.orchestrator.submit_task(
            "agent-a",
            "testing",
            payload if payload is not None else {
                "legacy_task_id": self.legacy_task_id,
                "target": "approved_tests",
            },
            approval_id=approval_id or self.approval_id,
        )

    def test_approved_legacy_record_transitions_agent_task_to_queued(self):
        task = self._submit()
        result = self.orchestrator.approve_task(
            task["task_id"], "human-reviewer", self.approval_id
        )
        self.assertEqual(result["status"], "queued")
        self.assertEqual(result["approval_id"], self.approval_id)

    def test_approval_validation_does_not_consume_legacy_approval(self):
        task = self._submit()
        self.orchestrator.approve_task(
            task["task_id"], "human-reviewer", self.approval_id
        )
        with self._db_connection(self.legacy_db) as con:
            approval_status = con.execute(
                "SELECT status FROM approvals WHERE id=?",
                (self.approval_id,),
            ).fetchone()[0]
            legacy_status = con.execute(
                "SELECT status FROM tasks WHERE id=?",
                (self.legacy_task_id,),
            ).fetchone()[0]
        self.assertEqual(approval_status, "approved_for_test_execution")
        self.assertEqual(legacy_status, "ready_for_execution")

    def test_wrong_legacy_task_binding_is_rejected(self):
        task = self._submit({"legacy_task_id": "different-task"})
        with self.assertRaises(AgentApprovalBridgeError):
            self.orchestrator.approve_task(
                task["task_id"], "human-reviewer", self.approval_id
            )
        self.assertEqual(
            self.store.get_task(task["task_id"])["status"],
            "awaiting_approval",
        )

    def test_missing_legacy_task_binding_is_rejected(self):
        task = self._submit({"target": "approved_tests"})
        with self.assertRaises(AgentApprovalBridgeError):
            self.orchestrator.approve_task(
                task["task_id"], "human-reviewer", self.approval_id
            )

    def test_mismatched_agent_approval_reference_is_rejected(self):
        task = self._submit()
        with self.assertRaises(AgentPolicyError):
            self.orchestrator.approve_task(
                task["task_id"], "human-reviewer", "another-approval"
            )

    def test_approval_validation_alone_does_not_execute_task(self):
        task = self._submit()
        executed = []
        self.orchestrator.executor = LegacyExecutorAdapter(
            self.legacy_db,
            dispatch=lambda category, db_path, legacy_id: (
                executed.append((category, db_path, legacy_id))
                or {"status": "completed", "legacy_task_id": legacy_id}
            ),
        )
        self.orchestrator.approve_task(
            task["task_id"], "human-reviewer", self.approval_id
        )
        self.assertEqual(executed, [])
        self.assertEqual(
            self.store.get_task(task["task_id"])["status"],
            "queued",
        )

        result = self.orchestrator.run_task(task["task_id"])
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(
            executed,
            [("testing", str(self.legacy_db), self.legacy_task_id)],
        )
        self.assertNotEqual(executed[0][2], task["task_id"])

    def test_approval_gated_task_cannot_execute_before_approval(self):
        task = self._submit()
        executed = []
        self.orchestrator.executor = (
            lambda category, payload: executed.append(category)
            or {"status": "completed"}
        )
        with self.assertRaises(AgentOrchestratorError):
            self.orchestrator.run_task(task["task_id"])
        self.assertEqual(executed, [])
        self.assertEqual(
            self.store.get_task(task["task_id"])["status"],
            "awaiting_approval",
        )

    def test_rejected_legacy_record_cancels_agent_task(self):
        task = self._submit()
        with self._db_connection(self.legacy_db) as con:
            con.execute(
                "UPDATE approvals SET status='rejected' WHERE id=?",
                (self.approval_id,),
            )
            con.execute(
                "UPDATE tasks SET status='rejected' WHERE id=?",
                (self.legacy_task_id,),
            )
        result = self.orchestrator.reject_task(
            task["task_id"], "human-reviewer", self.approval_id
        )
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(result["approval_id"], self.approval_id)

    def test_approved_legacy_record_cannot_be_used_as_rejection(self):
        task = self._submit()
        with self.assertRaises(AgentApprovalBridgeError):
            self.orchestrator.reject_task(
                task["task_id"], "human-reviewer", self.approval_id
            )
        self.assertEqual(
            self.store.get_task(task["task_id"])["status"],
            "awaiting_approval",
        )

    def test_rejection_requires_a_separate_trusted_validator(self):
        task = self._submit()
        orchestrator = AgentOrchestrator(
            self.store,
            approval_validator=self.bridge.validate_agent_task_approval,
        )
        with self.assertRaises(AgentOrchestratorError):
            orchestrator.reject_task(
                task["task_id"], "human-reviewer", self.approval_id
            )
        self.assertEqual(
            self.store.get_task(task["task_id"])["status"],
            "awaiting_approval",
        )

    def test_file_change_rejection_binds_related_protected_decision(self):
        detail = json.dumps(
            {"version": 1, "status": "planned", "category": "file_change"},
            separators=(",", ":"),
        )
        protected_raw = json.dumps(
            {
                "path": "sample.txt",
                "content": "proposed content",
                "original_sha256": "a" * 64,
            },
            separators=(",", ":"),
        )
        staged_hash = hashlib.sha256(protected_raw.encode("utf-8")).hexdigest()
        digest = hashlib.sha256(detail.encode("utf-8")).hexdigest()
        execution_payload = {
            "task_id": self.legacy_task_id,
            "plan_sha256": digest,
            "protected_change_approval_id": "protected-rejection-1",
            "staged_payload_sha256": staged_hash,
        }

        with self._db_connection(self.legacy_db) as con:
            con.execute(
                "UPDATE tasks SET status='rejected',detail=? WHERE id=?",
                (detail, self.legacy_task_id),
            )
            con.execute(
                "UPDATE approvals SET action=?,status='rejected',payload=? WHERE id=?",
                (
                    "file_change_execution_authorization",
                    json.dumps(execution_payload),
                    self.approval_id,
                ),
            )
            con.execute(
                "INSERT INTO approvals(id,action,status,payload) VALUES(?,?,?,?)",
                (
                    "protected-rejection-1",
                    "protected_file_change",
                    "pending",
                    protected_raw,
                ),
            )

        task = self.orchestrator.submit_task(
            "agent-a",
            "file_change",
            {"legacy_task_id": self.legacy_task_id},
            approval_id=self.approval_id,
        )
        with self.assertRaises(AgentApprovalBridgeError):
            self.orchestrator.reject_task(
                task["task_id"], "human-reviewer", self.approval_id
            )

        with self._db_connection(self.legacy_db) as con:
            con.execute(
                "UPDATE approvals SET status='rejected' WHERE id=?",
                ("protected-rejection-1",),
            )

        result = self.orchestrator.reject_task(
            task["task_id"], "human-reviewer", self.approval_id
        )
        self.assertEqual(result["status"], "cancelled")
        with self._db_connection(self.legacy_db) as con:
            statuses = con.execute(
                "SELECT id,status FROM approvals WHERE id IN (?,?) ORDER BY id",
                (self.approval_id, "protected-rejection-1"),
            ).fetchall()
        self.assertEqual(
            {row[0]: row[1] for row in statuses},
            {
                self.approval_id: "rejected",
                "protected-rejection-1": "rejected",
            },
        )

    def test_agent_cannot_approve_its_own_task_through_bridge(self):
        task = self._submit()
        with self.assertRaises(AgentPolicyError):
            self.orchestrator.approve_task(
                task["task_id"], "agent-a", self.approval_id
            )


if __name__ == "__main__":
    unittest.main()
