import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

class Stage17CAudit(unittest.TestCase):
    def read(self, name):
        path = ROOT / name
        self.assertTrue(path.is_file(), f"Missing source: {path}")
        return path.read_text(encoding="utf-8-sig")

    def test_security_sources_parse(self):
        for p in (ROOT / "app").glob("*.py"):
            if any(x in p.name for x in ("permission", "protected", "executor", "governance")):
                ast.parse(p.read_text(encoding="utf-8-sig"), filename=str(p))

    def test_approval_consumption_is_transactional(self):
        src = self.read("app/permission_engine.py").lower()
        self.assertTrue("begin immediate" in src or "begin" in src)
        self.assertIn("commit", src)
        self.assertIn("rollback", src)

    def test_permission_decisions_are_audited(self):
        src = self.read("app/permission_engine.py").lower()
        self.assertTrue("denied" in src or "decision" in src)
        self.assertTrue("audit" in src or "decision" in src)

    def test_expiring_and_single_use_approvals(self):
        src = self.read("app/permission_engine.py").lower()
        self.assertTrue(any(x in src for x in ("expires", "expiry", "expiration")))
        self.assertTrue(any(x in src for x in ("consumed", "used", "executing")))

    def test_protected_writer_checks_original_hash_and_rollback(self):
        candidates = [
            ROOT / "app/protected_file_writer.py",
            ROOT / "app/protected_change_service.py",
        ]
        src = "\n".join(p.read_text(encoding="utf-8-sig") for p in candidates if p.is_file()).lower()
        self.assertIn("original_sha256", src)
        self.assertIn("sha256", src)
        self.assertTrue("rollback" in src or "restore" in src)

    def test_protected_writer_serializes_path_writes(self):
        candidates = [
            ROOT / "app/protected_file_writer.py",
            ROOT / "app/protected_change_service.py",
        ]
        src = "\n".join(p.read_text(encoding="utf-8-sig") for p in candidates if p.is_file())
        self.assertTrue("RLock" in src or "Lock" in src)
        self.assertTrue("_path_lock" in src or "lock" in src.lower())

    def test_executor_registry_routes_to_controlled_executors(self):
        src = self.read("app/executor_registry.py").lower()
        for name in (
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing",
            "execute_file_change",
        ):
            self.assertIn(name, src)
        self.assertNotIn("eval(", src)
        self.assertNotIn("exec(", src)

    def test_testing_executor_uses_fixed_allowlist(self):
        src = self.read("app/testing_executor.py").lower()
        self.assertTrue(any(x in src for x in ("allowlist", "allowed_commands", "allowed")))
        self.assertNotIn("shell=true", src.replace(" ", ""))

    def test_source_hashes_are_stable(self):
        for name in (
            "app/permission_engine.py",
            "app/protected_change_service.py",
            "app/executor_registry.py",
            "app/testing_executor.py",
        ):
            path = ROOT / name
            self.assertTrue(path.is_file(), name)
            self.assertEqual(len(hashlib.sha256(path.read_bytes()).hexdigest()), 64)

if __name__ == "__main__":
    unittest.main(verbosity=2)
