import unittest
from pathlib import Path

from app.legacy_executor_adapter import (
    LegacyExecutorAdapter,
    LegacyExecutorAdapterError,
    SUPPORTED_CATEGORIES,
)


class LegacyExecutorAdapterTests(unittest.TestCase):
    def test_dispatches_all_supported_categories_with_legacy_task_id(self):
        calls = []
        def dispatch(category, db_path, task_id):
            calls.append((category, db_path, task_id))
            return {"status": "completed", "category": category}

        adapter = LegacyExecutorAdapter(Path("legacy.sqlite3"), dispatch=dispatch)
        for category in sorted(SUPPORTED_CATEGORIES):
            result = adapter(category, {"legacy_task_id": "legacy-123"})
            self.assertEqual(result["status"], "completed")

        self.assertEqual(
            calls,
            [
                (category, "legacy.sqlite3", "legacy-123")
                for category in sorted(SUPPORTED_CATEGORIES)
            ],
        )

    def test_agent_task_id_is_never_used_as_fallback(self):
        calls = []
        adapter = LegacyExecutorAdapter(
            "legacy.sqlite3",
            dispatch=lambda *args: calls.append(args) or {"status": "completed"},
        )
        with self.assertRaises(LegacyExecutorAdapterError):
            adapter("testing", {"task_id": "agent-task-123"})
        self.assertEqual(calls, [])

    def test_missing_or_invalid_legacy_task_id_is_rejected(self):
        adapter = LegacyExecutorAdapter("legacy.sqlite3", dispatch=lambda *a: {"status": "completed"})
        for payload in (
            {},
            {"legacy_task_id": ""},
            {"legacy_task_id": "   "},
            {"legacy_task_id": 123},
            {"legacy_task_id": "x" * 129},
            None,
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(LegacyExecutorAdapterError):
                    adapter("testing", payload)

    def test_unsupported_category_is_rejected_before_dispatch(self):
        calls = []
        adapter = LegacyExecutorAdapter(
            "legacy.sqlite3",
            dispatch=lambda *args: calls.append(args) or {"status": "completed"},
        )
        with self.assertRaises(LegacyExecutorAdapterError):
            adapter("development", {"legacy_task_id": "legacy-1"})
        self.assertEqual(calls, [])

    def test_non_dictionary_executor_result_is_rejected(self):
        adapter = LegacyExecutorAdapter("legacy.sqlite3", dispatch=lambda *a: "done")
        with self.assertRaises(LegacyExecutorAdapterError):
            adapter("testing", {"legacy_task_id": "legacy-1"})

    def test_failed_executor_result_is_not_reported_as_success(self):
        adapter = LegacyExecutorAdapter(
            "legacy.sqlite3",
            dispatch=lambda *a: {"status": "failed", "error": "denied"},
        )
        with self.assertRaises(LegacyExecutorAdapterError):
            adapter("file_change", {"legacy_task_id": "legacy-1"})

    def test_dispatch_exception_is_wrapped(self):
        def fail(*args):
            raise OSError("database unavailable")
        adapter = LegacyExecutorAdapter("legacy.sqlite3", dispatch=fail)
        with self.assertRaises(LegacyExecutorAdapterError) as caught:
            adapter("project_search", {"legacy_task_id": "legacy-1"})
        self.assertIsInstance(caught.exception.__cause__, OSError)

    def test_invalid_database_path_or_dispatch_is_rejected(self):
        with self.assertRaises(LegacyExecutorAdapterError):
            LegacyExecutorAdapter(" ")
        with self.assertRaises(LegacyExecutorAdapterError):
            LegacyExecutorAdapter("legacy.sqlite3", dispatch="not-callable")


if __name__ == "__main__":
    unittest.main()
