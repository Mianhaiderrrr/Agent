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


    def test_approval_hold_cannot_be_released_without_matching_reference(self):
        task = self.store.create_task(
            "agent-a", "testing", {}, awaiting_approval=True,
            approval_id="approval-correct",
        )
        for supplied in ("approval-wrong", "", None):
            with self.subTest(supplied=supplied):
                with self.assertRaises(TaskStoreError):
                    self.store.transition(
                        task["task_id"], "awaiting_approval", "queued",
                        approval_id=supplied, approved_by="human-reviewer",
                    )
        self.assertEqual(
            self.store.get_task(task["task_id"])["status"], "awaiting_approval"
        )

    def test_agent_cannot_approve_its_own_held_task(self):
        task = self.store.create_task(
            "agent-a", "file_change", {}, awaiting_approval=True,
            approval_id="approval-1",
        )
        with self.assertRaisesRegex(TaskStoreError, "cannot approve its own"):
            self.store.transition(
                task["task_id"], "awaiting_approval", "queued",
                approval_id="approval-1", approved_by=" AGENT-A ",
            )
        self.assertEqual(
            self.store.get_task(task["task_id"])["status"], "awaiting_approval"
        )

    def test_approval_release_requires_human_identity_and_reference(self):
        task = self.store.create_task(
            "agent-a", "testing", {}, awaiting_approval=True,
            approval_id="approval-1",
        )
        with self.assertRaisesRegex(TaskStoreError, "Approver identity"):
            self.store.transition(
                task["task_id"], "awaiting_approval", "queued",
                approval_id="approval-1",
            )
        released = self.store.transition(
            task["task_id"], "awaiting_approval", "queued",
            approval_id="approval-1", approved_by="human-reviewer",
        )
        self.assertEqual(released["status"], "queued")
        self.assertEqual(released["approved_by"], "human-reviewer")

    def test_approval_metadata_cannot_be_injected_on_other_transitions(self):
        task = self.store.create_task("agent-a", "project_search", {})
        with self.assertRaisesRegex(TaskStoreError, "only valid"):
            self.store.transition(
                task["task_id"], "queued", "running",
                approval_id="fake", approved_by="human-reviewer",
            )


if __name__ == "__main__":
    unittest.main()
