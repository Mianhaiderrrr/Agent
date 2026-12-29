import tempfile
import unittest
from pathlib import Path

from app.agent_policy import MAX_PAYLOAD_NESTING
from app.agent_task_store import AgentTaskStore, TaskStoreError


class AgentTaskStorePayloadBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.tmp.name) / "tasks.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_store_rejects_deep_payload_even_without_orchestrator(self):
        payload = {"leaf": "value"}
        for _ in range(MAX_PAYLOAD_NESTING + 1):
            payload = {"nested": payload}
        with self.assertRaisesRegex(TaskStoreError, "nesting limit"):
            self.store.create_task("agent", "project_search", payload)

    def test_store_rejects_oversized_payload(self):
        with self.assertRaisesRegex(TaskStoreError, "size limit"):
            self.store.create_task(
                "agent", "project_search", {"data": "x" * (64 * 1024)}
            )

    def test_store_rejects_deep_result_before_persistence(self):
        task = self.store.create_task("agent", "project_search", {})
        self.store.transition(task["task_id"], "queued", "running")
        result = {"leaf": "value"}
        for _ in range(MAX_PAYLOAD_NESTING + 1):
            result = {"nested": result}
        with self.assertRaisesRegex(TaskStoreError, "nesting limit"):
            self.store.transition(
                task["task_id"], "running", "succeeded", result=result
            )
        self.assertEqual(
            self.store.get_task(task["task_id"])["status"], "running"
        )

    def test_valid_payload_and_result_still_round_trip(self):
        task = self.store.create_task(
            "agent", "project_search", {"query": "README"}
        )
        self.store.transition(task["task_id"], "queued", "running")
        completed = self.store.transition(
            task["task_id"], "running", "succeeded",
            result={"matches": 2},
        )
        self.assertEqual(completed["result"], {"matches": 2})


if __name__ == "__main__":
    unittest.main()
