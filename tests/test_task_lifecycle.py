import tempfile
import time
import unittest
from pathlib import Path

from app.agent_task_store import AgentTaskStore
from app.task_lifecycle import TaskLifecycleError, TaskLifecycleManager


class TaskLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.tmp.name) / "agent.sqlite3")
        self.lifecycle = TaskLifecycleManager(self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def _running(self, marker="x", claimed_at=None):
        task = self.store.create_task("agent-a", "project_search", {"marker": marker})
        self.store.transition(task["task_id"], "queued", "running")
        if claimed_at is not None:
            with self.store._connect() as con:
                con.execute(
                    "UPDATE agent_tasks SET claimed_at = ? WHERE task_id = ?",
                    (claimed_at, task["task_id"]),
                )
        return self.store.get_task(task["task_id"])

    def test_lifecycle_query_indexes_are_created(self):
        with self.store._connect() as con:
            names = {
                row["name"]
                for row in con.execute("PRAGMA index_list(agent_tasks)")
            }
        self.assertIn("idx_agent_tasks_queued_oldest", names)
        self.assertIn("idx_agent_tasks_running_claimed", names)

    def test_stale_running_task_is_failed_not_requeued(self):
        task = self._running("stale", claimed_at=100.0)
        result = self.lifecycle.recover_stale_tasks(
            max_running_seconds=30, now=200.0
        )
        updated = self.store.get_task(task["task_id"])
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(updated["status"], "failed")
        self.assertIn("automatic replay is disabled", updated["error"])
        self.assertEqual(result["automatic_retries"], 0)

    def test_recent_running_task_is_left_untouched(self):
        task = self._running("recent", claimed_at=190.0)
        result = self.lifecycle.recover_stale_tasks(
            max_running_seconds=30, now=200.0
        )
        self.assertEqual(result["recovered"], 0)
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "running")

    def test_recovery_is_bounded_by_limit(self):
        tasks = [self._running(str(i), claimed_at=10.0 + i) for i in range(3)]
        result = self.lifecycle.recover_stale_tasks(
            max_running_seconds=1, limit=2, now=100.0
        )
        self.assertEqual(result["examined"], 2)
        self.assertEqual(result["recovered"], 2)
        self.assertEqual(
            sum(self.store.get_task(t["task_id"])["status"] == "failed" for t in tasks),
            2,
        )

    def test_old_stale_task_is_not_hidden_by_newer_running_tasks(self):
        stale = self._running("old-stale", claimed_at=10.0)
        for index in range(500):
            self._running(f"recent-{index}", claimed_at=190.0 + index / 1000)
        result = self.lifecycle.recover_stale_tasks(
            max_running_seconds=30, now=200.0, limit=1
        )
        updated = self.store.get_task(stale["task_id"])
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(updated["status"], "failed")
        self.assertEqual(updated["version"], stale["version"] + 1)

    def test_recovery_never_reexecutes_task(self):
        calls = []
        task = self._running("interrupted", claimed_at=1.0)
        result = self.lifecycle.recover_stale_tasks(
            max_running_seconds=1, now=100.0
        )
        self.assertEqual(calls, [])
        self.assertEqual(result["automatic_retries"], 0)
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "failed")

    def test_queued_task_can_be_cancelled(self):
        task = self.store.create_task("agent-a", "project_search", {})
        updated = self.lifecycle.cancel_pending_task(task["task_id"], reason="User cancelled.")
        self.assertEqual(updated["status"], "cancelled")
        self.assertEqual(updated["error"], "User cancelled.")

    def test_approval_waiting_task_can_be_cancelled(self):
        task = self.store.create_task(
            "agent-a", "testing", {}, awaiting_approval=True, approval_id="approval-1"
        )
        updated = self.lifecycle.cancel_pending_task(task["task_id"])
        self.assertEqual(updated["status"], "cancelled")

    def test_running_and_terminal_tasks_cannot_be_cancelled(self):
        running = self._running("active", claimed_at=time.time())
        succeeded = self.store.create_task("agent-a", "project_search", {})
        self.store.transition(succeeded["task_id"], "queued", "running")
        self.store.transition(succeeded["task_id"], "running", "succeeded")
        for task in (running, self.store.get_task(succeeded["task_id"])):
            with self.subTest(status=task["status"]):
                with self.assertRaises(TaskLifecycleError):
                    self.lifecycle.cancel_pending_task(task["task_id"])

    def test_unknown_task_is_reported(self):
        with self.assertRaises(Exception):
            self.lifecycle.cancel_pending_task("missing-task")

    def test_invalid_recovery_settings_are_rejected(self):
        for value in (0, -1, float("inf"), float("nan"), True, "bad"):
            with self.subTest(value=value):
                with self.assertRaises(TaskLifecycleError):
                    self.lifecycle.recover_stale_tasks(max_running_seconds=value)
        for value in (0, 501, True, 1.5):
            with self.subTest(limit=value):
                with self.assertRaises(TaskLifecycleError):
                    self.lifecycle.recover_stale_tasks(limit=value)


if __name__ == "__main__":
    unittest.main()
