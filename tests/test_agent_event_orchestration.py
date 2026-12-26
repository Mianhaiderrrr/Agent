import tempfile
import unittest
from pathlib import Path

from app.agent_events import AgentEventStore
from app.agent_orchestrator import AgentOrchestrator, AgentOrchestratorError
from app.agent_task_store import AgentTaskStore


class AgentEventOrchestrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.tasks = AgentTaskStore(root / "tasks.sqlite3")
        self.events = AgentEventStore(root / "events.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def event_types(self, task_id):
        return [
            item["event_type"]
            for item in reversed(self.events.list_events(task_id=task_id))
        ]

    def test_submission_execution_and_approval_events(self):
        orchestrator = AgentOrchestrator(
            self.tasks,
            executor=lambda category, payload: {"ok": True},
            approval_validator=lambda *args: True,
            approval_rejector=lambda *args: True,
            event_store=self.events,
        )

        read_task = orchestrator.submit_task(
            "agent-a", "project_search", {"query": "readme"}
        )
        orchestrator.run_task(read_task["task_id"])
        self.assertEqual(self.event_types(read_task["task_id"]), [
            "task.submitted",
            "task.execution_started",
            "task.execution_succeeded",
        ])

        approved_task = orchestrator.submit_task(
            "agent-a", "testing", {"target": "tests"},
            approval_id="approval-1",
        )
        orchestrator.approve_task(
            approved_task["task_id"], "reviewer", "approval-1"
        )
        orchestrator.run_task(approved_task["task_id"])
        self.assertEqual(self.event_types(approved_task["task_id"]), [
            "task.submitted",
            "task.approved",
            "task.execution_started",
            "task.execution_succeeded",
        ])

    def test_rejection_and_execution_failure_are_logged(self):
        def broken_executor(category, payload):
            raise RuntimeError("controlled failure")

        orchestrator = AgentOrchestrator(
            self.tasks,
            executor=broken_executor,
            approval_validator=lambda *args: True,
            approval_rejector=lambda *args: True,
            event_store=self.events,
        )

        rejected = orchestrator.submit_task(
            "agent-a", "testing", {}, approval_id="approval-2"
        )
        orchestrator.reject_task(
            rejected["task_id"], "reviewer", "approval-2"
        )
        self.assertEqual(self.event_types(rejected["task_id"]), [
            "task.submitted", "task.rejected"
        ])

        failed = orchestrator.submit_task(
            "agent-a", "project_search", {"query": "test"}
        )
        with self.assertRaises(AgentOrchestratorError):
            orchestrator.run_task(failed["task_id"])
        self.assertEqual(self.event_types(failed["task_id"]), [
            "task.submitted",
            "task.execution_started",
            "task.execution_failed",
        ])

    def test_event_store_failure_never_blocks_execution(self):
        class BrokenEventStore:
            def append(self, *args, **kwargs):
                raise OSError("telemetry unavailable")

        orchestrator = AgentOrchestrator(
            self.tasks,
            executor=lambda category, payload: {"ok": True},
            event_store=BrokenEventStore(),
        )
        task = orchestrator.submit_task(
            "agent-a", "project_search", {"query": "safe"}
        )
        result = orchestrator.run_task(task["task_id"])
        self.assertEqual(result["status"], "succeeded")


if __name__ == "__main__":
    unittest.main()