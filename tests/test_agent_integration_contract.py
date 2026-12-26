import tempfile
import unittest
from pathlib import Path
from app.agent_task_store import AgentTaskStore
from app.agent_policy import AgentPolicyError
from app.agent_orchestrator import AgentOrchestrator, AgentOrchestratorError
from app.agent_events import AgentEventStore

class IntegrationContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = AgentTaskStore(self.root / "tasks.sqlite3")
        self.events = AgentEventStore(self.root / "events.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_task_submission_and_execution(self):
        seen = []
        orchestrator = AgentOrchestrator(
            self.store,
            executor=lambda c, p: seen.append(c) or {"ok": True}
        )
        task = orchestrator.submit_task("agent-a", "project_search", {"query": "readme"})
        result = orchestrator.run_task(task["task_id"])
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(seen, ["project_search"])

    def test_approval_gated_task_does_not_execute(self):
        orchestrator = AgentOrchestrator(self.store, executor=lambda c, p: {"ok": True})
        task = orchestrator.submit_task(
            "agent-a", "testing", {"target": "tests"}, approval_id="approval-1"
        )
        self.assertEqual(task["status"], "awaiting_approval")
        with self.assertRaises(AgentOrchestratorError):
            orchestrator.run_task(task["task_id"])

    def test_agent_cannot_approve_itself(self):
        orchestrator = AgentOrchestrator(self.store, approval_validator=lambda *a: True)
        task = orchestrator.submit_task(
            "agent-a", "testing", {"target": "tests"}, approval_id="approval-1"
        )
        with self.assertRaises(AgentPolicyError):
            orchestrator.approve_task(task["task_id"], "agent-a", "approval-1")

    def test_event_store_records_task_activity(self):
        event = self.events.append("agent-a", "task.created", "created", task_id="t1")
        found = self.events.list_events(task_id="t1")
        self.assertEqual(found[0]["event_id"], event["event_id"])

    def test_unknown_category_fails_closed(self):
        orchestrator = AgentOrchestrator(self.store)
        with self.assertRaises(AgentPolicyError):
            orchestrator.submit_task("agent-a", "shell", {"command": "blocked"})

if __name__ == "__main__":
    unittest.main()