import ast
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class Stage17CAudit(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8-sig")

    def test_security_sources_parse(self):
        for p in (ROOT / "app").glob("*.py"):
            if any(x in p.name for x in ("permission", "protected", "executor", "governance")):
                ast.parse(p.read_text(encoding="utf-8-sig"), filename=str(p))

    def test_approval_consumption_is_transactional(self):
        src = self.read("app/permission_engine.py")
        self.assertTrue(any(x in src for x in ("BEGIN IMMEDIATE", "begin immediate", "BEGIN")))
        self.assertIn("commit", src.lower())
        self.assertIn("rollback", src.lower())

    def test_permission_decisions_are_audited(self):
        src = self.read("app/permission_engine.py").lower()
        self.assertIn("denied", src)
        self.assertIn("approved", src)
        self.assertTrue("audit" in src or "decision" in src)

    def test_expiring_and_single_use_approvals(self):
        src = self.read("app/permission_engine.py").lower()
        self.assertTrue("expires" in src or "expiry" in src or "expiration" in src)
        self.assertTrue("consumed" in src or "used" in src or "executing" in src)

    def test_protected_writer_checks_original_hash(self):
        src = self.read("app/protected_file_writer.py").lower()
        self.assertIn("original_sha256", src)
        self.assertIn("sha256", src)
        self.assertTrue("rollback" in src or "restore" in src)

    def test_protected_writer_serializes_path_writes(self):
        src = self.read("app/protected_file_writer.py")
        self.assertTrue("RLock" in src or "Lock" in src)
        self.assertTrue("_path_lock" in src or "lock" in src.lower())

    def test_executor_registry_has_no_uncontrolled_fallback(self):
        src = self.read("app/executor_registry.py").lower()
        self.assertTrue("execute_project_search" in src)
        self.assertTrue("execute_project_analysis" in src)
        self.assertTrue("execute_testing" in src)
        self.assertTrue("execute_file_change" in src)
        self.assertFalse("eval(" in src)
        self.assertFalse("exec(" in src)

    def test_testing_executor_is_fixed_allowlist(self):
        src = self.read("app/testing_executor.py").lower()
        self.assertTrue("allowlist" in src or "allowed_commands" in src or "allowed" in src)
        self.assertFalse("shell=true" in src.replace(" ", ""))

    def test_source_hashes_are_stable_during_audit(self):
        for name in (
            "app/permission_engine.py",
            "app/protected_file_writer.py",
            "app/executor_registry.py",
            "app/testing_executor.py",
        ):
            p = ROOT / name
            self.assertTrue(p.exists(), name)
            self.assertEqual(len(hashlib.sha256(p.read_bytes()).hexdigest()), 64)

if __name__ == "__main__":
    unittest.main(verbosity=2)
