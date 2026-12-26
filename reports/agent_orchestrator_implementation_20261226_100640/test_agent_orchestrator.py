import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))

from app.agent_task_store import AgentTaskStore
from app.agent_orchestrator import AgentOrchestrator, AgentOrchestratorError


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.temp.name) / "agent.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def test_read_task_submit_and_execute(self):
        calls = []
        def executor(category, payload):
            calls.append((category, payload))
            return {"ok": True}

        orchestrator = AgentOrchestrator(self.store, executor=executor)
        task = orchestrator.submit_task(
            "agent-a", "project_search", {"query": "local"}
        )
        result = orchestrator.run_task(task["task_id"])
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(len(calls), 1)

    def test_testing_task_waits_for_approval(self):
        orchestrator = AgentOrchestrator(self.store, executor=lambda c, p: {"ok": True})
        task = orchestrator.submit_task(
            "agent-a", "testing", {"target": "unit"},
            approval_id="approval-test",
        )
        self.assertEqual(task["status"], "awaiting_approval")
        with self.assertRaises(AgentOrchestratorError):
            orchestrator.run_task(task["task_id"])

    def test_no_approval_validator_means_fail_closed(self):
        orchestrator = AgentOrchestrator(self.store)
        task = orchestrator.submit_task(
            "agent-a", "testing", {"target": "unit"},
            approval_id="approval-test",
        )
        with self.assertRaises(AgentOrchestratorError):
            orchestrator.approve_task(
                task["task_id"], "human-user", "approval-test"
            )
        self.assertEqual(
            orchestrator.get_task(task["task_id"])["status"],
            "awaiting_approval",
        )

    def test_agent_cannot_approve_itself(self):
        orchestrator = AgentOrchestrator(
            self.store, approval_validator=lambda *args: True
        )
        task = orchestrator.submit_task(
            "agent-a", "testing", {"target": "unit"},
            approval_id="approval-test",
        )
        with self.assertRaises(ValueError):
            orchestrator.approve_task(
                task["task_id"], "agent-a", "approval-test"
            )

    def test_approval_reference_must_match(self):
        orchestrator = AgentOrchestrator(
            self.store, approval_validator=lambda *args: True
        )
        task = orchestrator.submit_task(
            "agent-a", "testing", {"target": "unit"},
            approval_id="approval-test",
        )
        with self.assertRaises(ValueError):
            orchestrator.approve_task(
                task["task_id"], "human-user", "wrong-id"
            )

    def test_approval_does_not_execute_task(self):
        calls = []
        orchestrator = AgentOrchestrator(
            self.store,
            executor=lambda c, p: calls.append(c) or {"ok": True},
            approval_validator=lambda *args: True,
        )
        task = orchestrator.submit_task(
            "agent-a", "testing", {"target": "unit"},
            approval_id="approval-test",
        )
        approved = orchestrator.approve_task(
            task["task_id"], "human-user", "approval-test"
        )
        self.assertEqual(approved["status"], "queued")
        self.assertEqual(calls, [])

    def test_file_change_requires_approval(self):
        orchestrator = AgentOrchestrator(self.store)
        task = orchestrator.submit_task(
            "agent-a", "file_change", {"target": "sample"},
            approval_id="approval-file",
        )
        self.assertEqual(task["status"], "awaiting_approval")

    def test_blocked_categories_rejected(self):
        orchestrator = AgentOrchestrator(self.store)
        for category in ("development", "general", "shell"):
            with self.assertRaises(ValueError):
                orchestrator.submit_task("agent-a", category, {})

    def test_executor_failure_marks_task_failed(self):
        def executor(category, payload):
            raise RuntimeError("simulated failure")

        orchestrator = AgentOrchestrator(self.store, executor=executor)
        task = orchestrator.submit_task("agent-a", "project_search", {})
        with self.assertRaises(AgentOrchestratorError):
            orchestrator.run_task(task["task_id"])
        self.assertEqual(
            orchestrator.get_task(task["task_id"])["status"], "failed"
        )

    def test_missing_executor_fails_closed(self):
        orchestrator = AgentOrchestrator(self.store)
        task = orchestrator.submit_task("agent-a", "project_search", {})
        with self.assertRaises(AgentOrchestratorError):
            orchestrator.run_task(task["task_id"])

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(OrchestratorTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"AGENT_ORCHESTRATOR_TESTS={result.testsRun}")
    print(f"AGENT_ORCHESTRATOR_FAILURES={len(result.failures)+len(result.errors)}")
    raise SystemExit(0 if result.wasSuccessful() else 1)