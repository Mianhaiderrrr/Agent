import tempfile
import threading
import unittest
from pathlib import Path

from build_task_store_prototype import (
    AgentTaskStore, InvalidTaskTransition, TaskNotFound, TaskStoreError
)


class TaskStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.tmp.name) / "tasks.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def create(self, **kwargs):
        return self.store.create_task(
            "agent-local", "project_search", {"query": "test"}, **kwargs
        )

    def test_create_and_read_task(self):
        task = self.create()
        self.assertEqual(task["status"], "queued")
        self.assertEqual(self.store.get_task(task["task_id"])["payload"]["query"], "test")

    def test_awaiting_approval_requires_reference(self):
        with self.assertRaises(TaskStoreError):
            self.create(awaiting_approval=True)
        task = self.create(awaiting_approval=True, approval_id="approval-123")
        self.assertEqual(task["status"], "awaiting_approval")

    def test_approval_state_cannot_directly_start_running(self):
        task = self.create(awaiting_approval=True, approval_id="approval-123")
        with self.assertRaises(InvalidTaskTransition):
            self.store.transition(
                task["task_id"], "awaiting_approval", "running"
            )

    def test_approval_must_be_released_to_queue_with_reference(self):
        task = self.create(awaiting_approval=True, approval_id="approval-123")
        with self.assertRaises(InvalidTaskTransition):
            self.store.transition(task["task_id"], "awaiting_approval", "queued")
        queued = self.store.transition(
            task["task_id"], "awaiting_approval", "queued",
            approval_id="validated-approval-reference"
        )
        self.assertEqual(queued["status"], "queued")

    def test_claim_is_atomic_and_claims_only_one(self):
        self.create()
        claimed = self.store.claim_next()
        self.assertEqual(claimed["status"], "running")
        self.assertIsNone(self.store.claim_next())

    def test_concurrent_claims_do_not_duplicate_task(self):
        self.create()
        results = []
        lock = threading.Lock()

        def worker():
            value = self.store.claim_next()
            with lock:
                results.append(value)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(sum(value is not None for value in results), 1)

    def test_terminal_state_cannot_be_reopened(self):
        task = self.create()
        self.store.transition(task["task_id"], "queued", "cancelled")
        with self.assertRaises(InvalidTaskTransition):
            self.store.transition(task["task_id"], "cancelled", "queued")

    def test_conditional_transition_rejects_stale_status(self):
        task = self.create()
        self.store.transition(task["task_id"], "queued", "cancelled")
        with self.assertRaises(InvalidTaskTransition):
            self.store.transition(task["task_id"], "queued", "running")

    def test_unknown_task_is_rejected(self):
        with self.assertRaises(TaskNotFound):
            self.store.get_task("missing")

    def test_list_filters_and_limits(self):
        self.create()
        self.create()
        self.assertEqual(len(self.store.list_tasks(agent_id="agent-local")), 2)
        with self.assertRaises(TaskStoreError):
            self.store.list_tasks(limit=501)


if __name__ == "__main__":
    unittest.main(verbosity=2)
