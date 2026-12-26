import sys
import unittest
from pathlib import Path
from uuid import uuid4

ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))

from app.agent_policy import classify_agent_task, validate_task_payload
from app.agent_task_store import AgentTaskStore, TaskStoreError

class OrchestratorContractTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.temp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.temp.name) / "tasks.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def test_read_policy_does_not_require_approval(self):
        self.assertFalse(classify_agent_task("project_search")["approval_required"])
        self.assertFalse(classify_agent_task("project_analysis")["approval_required"])

    def test_testing_policy_requires_approval(self):
        self.assertTrue(classify_agent_task("testing")["approval_required"])

    def test_file_change_policy_requires_approval(self):
        self.assertTrue(classify_agent_task("file_change")["approval_required"])

    def test_blocked_categories_rejected(self):
        for category in ("development", "general", "shell"):
            with self.assertRaises(ValueError):
                classify_agent_task(category)

    def test_payload_validation_before_store(self):
        with self.assertRaises(ValueError):
            validate_task_payload({"large": "x" * 70000})

    def test_task_creation_and_read(self):
        task = self.store.create_task(
            "agent-test", "project_search", {"query": "sample"}
        )
        loaded = self.store.get_task(task["task_id"])
        self.assertEqual(loaded["category"], "project_search")
        self.assertEqual(loaded["status"], "queued")

    def test_approval_gated_task_requires_reference(self):
        with self.assertRaises(TaskStoreError):
            self.store.create_task(
                "agent-test", "file_change", {"target": "sample"},
                awaiting_approval=True,
            )

    def test_approval_gated_task_starts_waiting_with_reference(self):
        approval_id = "approval-" + uuid4().hex
        task = self.store.create_task(
            "agent-test", "file_change", {"target": "sample"},
            awaiting_approval=True, approval_id=approval_id,
        )
        self.assertEqual(task["status"], "awaiting_approval")
        self.assertEqual(task["approval_id"], approval_id)

    def test_claim_is_not_policy_authorization(self):
        task = self.store.create_task(
            "agent-test", "project_search", {"query": "sample"}
        )
        claimed = self.store.claim_next()
        self.assertEqual(claimed["task_id"], task["task_id"])
        self.assertEqual(claimed["status"], "running")

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(OrchestratorContractTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"ORCHESTRATOR_CONTRACT_TESTS={result.testsRun}")
    print(f"ORCHESTRATOR_CONTRACT_FAILURES={len(result.failures)+len(result.errors)}")
    raise SystemExit(0 if result.wasSuccessful() else 1)