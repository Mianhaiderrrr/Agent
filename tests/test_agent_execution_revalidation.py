import tempfile
import unittest
from pathlib import Path

from app.agent_task_store import AgentTaskStore
from app.agent_orchestrator import (
    AgentOrchestrator,
    AgentOrchestratorError,
)


class ExecutionApprovalRevalidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(
            Path(self.tmp.name) / "agent.sqlite3"
        )
        self.valid = True
        self.calls = []
        self.executions = []

        def validator(task, approver, approval):
            self.calls.append((approver, approval))
            return self.valid

        def executor(category, payload):
            self.executions.append(category)
            return {"status": "completed"}

        self.orchestrator = AgentOrchestrator(
            self.store,
            executor=executor,
            approval_validator=validator,
        )

        self.task = self.orchestrator.submit_task(
            "agent-a",
            "testing",
            {"legacy_task_id": "legacy-test-1"},
            approval_id="approval-1",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def approve(self):
        return self.orchestrator.approve_task(
            self.task["task_id"],
            "human-reviewer",
            "approval-1",
        )

    def test_approver_is_persisted_and_revalidated_before_execution(self):
        approved = self.approve()
        self.assertEqual(approved["approved_by"], "human-reviewer")
        self.assertEqual(len(self.calls), 1)

        result = self.orchestrator.run_task(self.task["task_id"])

        self.assertEqual(len(self.calls), 2)
        self.assertEqual(
            self.calls[-1],
            ("human-reviewer", "approval-1"),
        )
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(self.executions, ["testing"])

    def test_revoked_approval_blocks_execution(self):
        self.approve()
        self.valid = False

        with self.assertRaises(AgentOrchestratorError):
            self.orchestrator.run_task(self.task["task_id"])

        current = self.store.get_task(self.task["task_id"])
        self.assertEqual(current["status"], "queued")
        self.assertEqual(self.executions, [])
        self.assertEqual(len(self.calls), 2)

    def test_missing_approver_fails_closed(self):
        self.approve()

        with self.store._connect() as con:
            con.execute(
                "UPDATE agent_tasks SET approved_by=NULL WHERE task_id=?",
                (self.task["task_id"],),
            )

        with self.assertRaises(AgentOrchestratorError):
            self.orchestrator.run_task(self.task["task_id"])

        self.assertEqual(self.executions, [])
        self.assertEqual(len(self.calls), 1)


if __name__ == "__main__":
    unittest.main()
