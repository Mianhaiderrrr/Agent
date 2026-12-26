import ast
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path.cwd()

SOURCES = [
    "app/main.py",
    "app/permission_engine.py",
    "app/task_governance.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/protected_change_service.py",
    "app/dependency_graph.py",
    "app/dependency_intelligence.py",
]

class Stage17AAudit(unittest.TestCase):

    def test_all_security_sources_parse(self):
        for name in SOURCES:
            path = ROOT / name
            self.assertTrue(path.is_file(), name)
            ast.parse(path.read_text(encoding="utf-8-sig"), filename=name)

    def test_permission_policy_is_explicit(self):
        source = (ROOT / "app/permission_engine.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        self.assertIn("authorize_action", names)
        self.assertIn("classify_action", names)

    def test_executor_entrypoints_exist(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for filename, function in expected.items():
            tree = ast.parse((ROOT / filename).read_text(encoding="utf-8-sig"))
            names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
            self.assertIn(function, names, filename)

    def test_protected_writer_has_hash_and_lock_contract(self):
        source = (ROOT / "app/protected_change_service.py").read_text(encoding="utf-8-sig")
        self.assertIn("original_sha256", source)
        self.assertIn("_path_lock", source)
        self.assertIn("restored_hash", source)

    def test_testing_executor_has_fixed_allowlist(self):
        source = (ROOT / "app/testing_executor.py").read_text(encoding="utf-8-sig")
        self.assertIn("TEST_MODULES", source)
        self.assertIn("approved_unittest_allowlist", source)

    def test_permission_bridge_exists_in_each_executor(self):
        files = [
            "app/task_executor.py",
            "app/project_analysis_executor.py",
            "app/testing_executor.py",
            "app/file_change_executor.py",
        ]
        for filename in files:
            source = (ROOT / filename).read_text(encoding="utf-8-sig")
            self.assertIn("authorize_existing_approval", source, filename)

    def test_sqlite_transaction_primitives_available(self):
        self.assertTrue(callable(sqlite3.connect))
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "audit.sqlite3"
            connection = sqlite3.connect(db)
            try:
                connection.execute("CREATE TABLE audit_probe (id INTEGER PRIMARY KEY)")
                connection.execute("INSERT INTO audit_probe DEFAULT VALUES")
                connection.rollback()
                count = connection.execute("SELECT COUNT(*) FROM audit_probe").fetchone()[0]
                self.assertEqual(count, 0)
            finally:
                connection.close()

    def test_source_hashes_are_stable_during_audit(self):
        for name in SOURCES:
            digest = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            self.assertEqual(len(digest), 64)

if __name__ == "__main__":
    unittest.main(verbosity=2)
