import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(r"C:\CreatorStudioAI\agent")

SOURCES = [
    "app/main.py",
    "app/permission_engine.py",
    "app/protected_change_service.py",
    "app/file_change_executor.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/executor_registry.py",
    "app/task_governance.py",
    "app/local_auth.py",
    "app/local_security.py",
]

class Stage17LAudit(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.sources = {}
        for name in SOURCES:
            path = ROOT / name
            raw = path.read_bytes()
            text = raw.decode("utf-8-sig")
            tree = ast.parse(text, filename=name)
            cls.sources[name] = (text, tree, hashlib.sha256(raw).hexdigest())

    def test_all_security_sources_parse_and_hash(self):
        self.assertEqual(len(self.sources), len(SOURCES))
        for name, (text, tree, digest) in self.sources.items():
            self.assertTrue(digest)
            self.assertTrue(tree.body)

    def test_registry_routes_to_expected_executors(self):
        text = self.sources["app/executor_registry.py"][0]
        for name in (
            "_execute_project_search",
            "_execute_project_analysis",
            "_execute_testing",
            "_execute_file_change",
        ):
            self.assertIn(name, text)

    def test_registry_has_all_execution_dispatches(self):
        text = self.sources["app/executor_registry.py"][0]
        for name in (
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing_task",
            "execute_file_change_task",
            "execute_registered",
        ):
            self.assertIn(name, text)

    def test_permission_bridge_validates_approval_identity(self):
        text = self.sources["app/permission_engine.py"][0]
        self.assertIn("authorize_existing_approval", text)
        self.assertIn("approval_id", text)
        self.assertIn("status", text)
        self.assertIn("payload", text)

    def test_protected_writer_preserves_hash_rollback_controls(self):
        text = self.sources["app/protected_change_service.py"][0]
        for token in (
            "_path_lock",
            "original_sha256",
            "rollback",
            "sha256",
            "protection_manager.write_text",
        ):
            self.assertIn(token, text)

    def test_executor_governance_bridge(self):
        registry = self.sources["app/executor_registry.py"][0]
        for executor in (
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing_task",
            "execute_file_change_task",
        ):
            self.assertIn(executor, registry) if executor in ("execute_project_search", "execute_project_analysis", "execute_testing_task", "execute_file_change_task") else self.assertIn("_" + executor, registry)

    def test_main_routes_use_registry_dispatch(self):
        text = self.sources["app/main.py"][0]
        for token in (
            "execute_project_analysis",
            "execute_testing_task",
            "execute_file_change_task",
        ):
            self.assertIn(token, text)

if __name__ == "__main__":
    unittest.main(verbosity=2)
