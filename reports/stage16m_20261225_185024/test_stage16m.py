import ast
import hashlib
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(os.environ["STAGE16M_ROOT"])
AUDIT = Path(os.environ["STAGE16M_AUDIT"])
sys.path.insert(0, str(ROOT))

from app.permission_engine import (
    init_permission_db,
    issue_approval,
    authorize_action,
    PermissionDenied,
    ApprovalRequired,
)
import tempfile

TARGETS = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/main.py",
]

def source_hashes():
    return {
        p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
        for p in TARGETS
    }

class Stage16MTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "permissions.sqlite3"
        init_permission_db(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_approval_cannot_cross_categories(self):
        details = {"target": "safe"}
        approval = issue_approval(
            self.db, "write", "local_write", details
        )
        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "write", "protected_write",
                details, approval["approval_id"]
            )

    def test_approval_cannot_cross_database(self):
        other = Path(self.temp.name) / "other.sqlite3"
        init_permission_db(other)
        details = {"target": "safe"}
        approval = issue_approval(
            self.db, "write", "local_write", details
        )
        with self.assertRaises(PermissionDenied):
            authorize_action(
                other, "write", "local_write",
                details, approval["approval_id"]
            )

    def test_read_action_does_not_need_approval(self):
        result = authorize_action(
            self.db, "inspect", "read", {"target": "project"}
        )
        self.assertTrue(result.get("allowed", True))

    def test_system_action_is_denied(self):
        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "system_command", "system",
                {"command": "blocked"}
            )

    def test_external_action_is_denied(self):
        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "external_request", "external",
                {"destination": "blocked"}
            )

    def test_execution_approval_statuses_are_distinct(self):
        source = (ROOT / "app/main.py").read_text(encoding="utf-8")
        required = [
            "approved_for_read_only_execution",
            "approved_for_test_execution",
            "approved_for_file_change_execution",
            "approved_not_executed",
        ]
        for status in required:
            self.assertIn(status, source)

    def test_executor_claims_are_transactional(self):
        for relative in TARGETS[1:5]:
            source = (ROOT / relative).read_text(encoding="utf-8-sig")
            tree = ast.parse(source)
            functions = [
                n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name.startswith("execute_")
            ]
            self.assertTrue(functions, relative)
            for fn in functions:
                segment = ast.get_source_segment(source, fn) or ""
                if "authorize_existing_approval" in segment:
                    self.assertIn("BEGIN IMMEDIATE", segment)

def main():
    before = source_hashes()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Stage16MTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    after = source_hashes()
    unchanged = before == after

    print("APPLICATION_SOURCE_UNCHANGED=" + str(unchanged))
    print("STAGE16M_SECURITY_TESTS=" +
          ("PASS" if result.wasSuccessful() and unchanged else "FAIL"))
    raise SystemExit(0 if result.wasSuccessful() and unchanged else 1)

if __name__ == "__main__":
    main()
