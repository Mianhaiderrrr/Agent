import unittest
from unittest.mock import patch

from app import executor_registry as registry


class ExecutorRegistryTests(unittest.TestCase):

    def test_project_search_is_registered(self):
        self.assertIn("project_search", registry.registered_executors())

    def test_file_change_is_registered(self):
        self.assertIn("file_change", registry.registered_executors())

    def test_testing_is_registered(self):
        self.assertIn("testing", registry.registered_executors())

    def test_project_analysis_is_registered(self):
        self.assertIn("project_analysis", registry.registered_executors())

    def test_other_categories_remain_disabled(self):
        for category in ("development", "general"):
            self.assertNotIn(category, registry.registered_executors())
    def test_unknown_category_rejected(self):
        with self.assertRaises(registry.ExecutorRegistryError):
            registry.execute_registered("unknown")

    def test_unregistered_category_rejected(self):
        with self.assertRaises(registry.ExecutorRegistryError):
            registry.execute_registered("development")

    def test_invalid_handler_rejected(self):
        with self.assertRaises(registry.ExecutorRegistryError):
            registry.register_executor("testing", "not-callable")

    def test_duplicate_registration_rejected(self):
        with patch.dict(registry._EXECUTORS, {}, clear=True):
            registry.register_executor("testing", lambda: "ok")
            with self.assertRaises(registry.ExecutorRegistryError):
                registry.register_executor("testing", lambda: "again")

    def test_dispatch_arguments(self):
        handler = lambda value, flag=False: (value, flag)
        with patch.dict(registry._EXECUTORS, {"testing": handler}):
            result = registry.execute_registered(
                "testing", "verified", flag=True
            )
        self.assertEqual(result, ("verified", True))

    def test_project_search_wrapper_dispatches(self):
        handler = lambda db, task: (db, task)
        with patch.dict(registry._EXECUTORS, {"project_search": handler}):
            result = registry.execute_project_search("test.db", "task-1")
        self.assertEqual(result, ("test.db", "task-1"))


if __name__ == "__main__":
    unittest.main()
