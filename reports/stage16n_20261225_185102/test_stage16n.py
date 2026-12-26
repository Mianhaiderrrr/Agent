import ast
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(os.environ["STAGE16N_ROOT"])
sys.path.insert(0, str(ROOT))

TARGETS = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/main.py",
]

def hashes():
    return {
        p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
        for p in TARGETS
    }

class Stage16NTests(unittest.TestCase):
    def test_sqlite_connection_cleanup(self):
        import sqlite3
        from app.permission_engine import init_permission_db

        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "cleanup.sqlite3"
            init_permission_db(db)
            con = sqlite3.connect(db)
            con.execute("SELECT 1")
            con.close()
            self.assertTrue(db.exists())

    def test_all_permission_policies_are_explicit(self):
        from app.permission_engine import POLICIES
        expected = {"read", "local_write", "protected_write", "external", "system"}
        self.assertEqual(set(POLICIES), expected)
        self.assertFalse(POLICIES["external"]["allowed"])
        self.assertFalse(POLICIES["system"]["allowed"])

    def test_executor_entrypoints_are_unique(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for relative, name in expected.items():
            tree = ast.parse(
                (ROOT / relative).read_text(encoding="utf-8-sig")
            )
            matches = [
                n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == name
            ]
            self.assertEqual(len(matches), 1, relative)

    def test_only_file_change_executor_owns_protected_writer(self):
        service = (ROOT / "app/protected_change_service.py").read_text(encoding="utf-8-sig")
        executor = (ROOT / "app/file_change_executor.py").read_text(encoding="utf-8-sig")
        main = (ROOT / "app/main.py").read_text(encoding="utf-8-sig")

        service_tree = ast.parse(service)
        definitions = [
            node for node in ast.walk(service_tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "execute_approved_change"
        ]
        self.assertEqual(len(definitions), 1)

        self.assertIn("from app.protected_change_service import execute_approved_change", executor)
        self.assertIn("execute_approved_change", main)

        executor_tree = ast.parse(executor)
        executor_calls = [
            node for node in ast.walk(executor_tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "change_fn"
        ]
        self.assertEqual(len(executor_calls), 1)

    def test_permission_audit_table_has_required_fields(self):
        from app.permission_engine import init_permission_db
        import sqlite3

        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "audit.sqlite3"
            init_permission_db(db)
            con = sqlite3.connect(db)
            columns = {
                row[1] for row in con.execute(
                    "PRAGMA table_info(permission_audit)"
                )
            }
            con.close()
            self.assertTrue({
                "action", "category", "decision",
                "approval_id", "details_hash", "created_at"
            }.issubset(columns))

def main():
    before = hashes()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Stage16NTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    unchanged = before == hashes()

    print("APPLICATION_SOURCE_UNCHANGED=" + str(unchanged))
    print("STAGE16N_HARDENING_AUDIT=" +
          ("PASS" if result.wasSuccessful() and unchanged else "FAIL"))
    raise SystemExit(0 if result.wasSuccessful() and unchanged else 1)

if __name__ == "__main__":
    main()
