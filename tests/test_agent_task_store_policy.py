import tempfile
import unittest
from pathlib import Path

from app.agent_task_store import AgentTaskStore, TaskStoreError


class AgentTaskStorePolicyBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.tmp.name) / "tasks.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_store_rejects_unknown_and_blocked_categories(self):
        for category in ("shell", "development", "general", ""):
            with self.subTest(category=category):
                with self.assertRaises(TaskStoreError):
                    self.store.create_task("agent", category, {})

    def test_approval_gated_categories_cannot_enter_queue_directly(self):
        for category in ("testing", "file_change"):
            with self.subTest(category=category):
                with self.assertRaisesRegex(TaskStoreError, "awaiting approval"):
                    self.store.create_task("agent", category, {})

    def test_approval_gated_categories_are_held_with_valid_reference(self):
        for category in ("testing", "file_change"):
            with self.subTest(category=category):
                task = self.store.create_task(
                    "agent", category, {}, awaiting_approval=True,
                    approval_id="approval-123",
                )
                self.assertEqual(task["status"], "awaiting_approval")
                self.assertEqual(task["category"], category)

    def test_category_is_normalized_before_persistence(self):
        task = self.store.create_task("agent", " PROJECT_SEARCH ", {})
        self.assertEqual(task["category"], "project_search")

    def test_approval_reference_is_bounded_and_nonempty(self):
        for reference in ("", " " , "x" * 201, 123):
            with self.subTest(reference=reference):
                with self.assertRaises(TaskStoreError):
                    self.store.create_task(
                        "agent", "testing", {}, awaiting_approval=True,
                        approval_id=reference,
                    )

    def test_approval_flag_requires_boolean(self):
        for value in (1, "true", None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(TaskStoreError, "boolean"):
                    self.store.create_task(
                        "agent", "project_search", {}, awaiting_approval=value
                    )

    def test_read_only_task_can_be_held_for_manual_review(self):
        task = self.store.create_task(
            "agent", "project_search", {}, awaiting_approval=True,
            approval_id="review-1",
        )
        self.assertEqual(task["status"], "awaiting_approval")


if __name__ == "__main__":
    unittest.main()
