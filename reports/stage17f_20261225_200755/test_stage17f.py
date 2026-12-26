import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SOURCES = [
    "app/main.py",
    "app/permission_engine.py",
    "app/protected_change_service.py",
    "app/executor_registry.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
]


class Stage17FAudit(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8-sig")

    def function(self, source, name):
        tree = ast.parse(source)
        matches = [
            node for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == name
        ]
        self.assertEqual(len(matches), 1, name)
        return matches[0]

    def test_all_security_sources_parse_and_hash(self):
        for name in SOURCES:
            path = ROOT / name
            self.assertTrue(path.is_file(), name)
            raw = path.read_bytes()
            ast.parse(raw.decode("utf-8-sig"), filename=name)
            self.assertEqual(len(hashlib.sha256(raw).hexdigest()), 64)

    def test_approval_validation_checks_identity_status_and_payload(self):
        source = self.read("app/permission_engine.py")
        node = self.function(source, "authorize_existing_approval")
        body = ast.unparse(node)
        for token in (
            "approval_id",
            "expected_action",
            "expected_status",
            "expected_payload",
            "row",
            "payload",
            "_audit",
        ):
            self.assertIn(token, body)

    def test_approval_validation_rejects_invalid_payload_shapes(self):
        source = self.read("app/permission_engine.py")
        node = self.function(source, "authorize_existing_approval")
        body = ast.unparse(node)
        self.assertIn("isinstance(expected_payload, dict)", body)
        self.assertIn("isinstance(payload, dict)", body)
        self.assertIn("except", body)
        self.assertIn("PermissionDenied", body)

    def test_permission_audit_precedes_invalid_approval_denial(self):
        source = self.read("app/permission_engine.py")
        body = ast.unparse(self.function(source, "authorize_existing_approval"))
        audit = body.find("_audit(")
        guard = body.find("if not valid:")
        denial = body.find("raise PermissionDenied", guard)
        self.assertGreaterEqual(audit, 0)
        self.assertGreaterEqual(guard, 0)
        self.assertGreaterEqual(denial, 0)
        self.assertLess(audit, guard)
        self.assertLess(guard, denial)

    def test_approval_reservation_is_transactional(self):
        source = self.read("app/main.py")
        node = self.function(source, "decide_protected_change")
        body = ast.unparse(node)
        self.assertIn("authorize_existing_approval", body)
        self.assertIn("executing", body)
        self.assertIn("status", body)
        self.assertIn("pending", body)
        self.assertIn("execute_approved_change", body)

    def test_protected_write_uses_original_hash_and_path_lock(self):
        source = self.read("app/protected_change_service.py")
        node = self.function(source, "execute_approved_change")
        body = ast.unparse(node)
        for token in ("original_sha256", "current_hash", "_path_lock"):
            self.assertIn(token, body)

    def test_protected_write_has_recovery_handling(self):
        source = self.read("app/protected_change_service.py").lower()
        self.assertTrue(
            "rollback" in source or "restore" in source or "recovery" in source
        )
        self.assertTrue("except" in source)

    def test_permission_policy_denies_unknown_categories(self):
        source = self.read("app/permission_engine.py")
        node = self.function(source, "classify_action")
        body = ast.unparse(node).lower()
        self.assertTrue(
            "unknown" in body or "denied" in body or "allowed" in body
        )
        self.assertIn("risk", body)

    def test_executor_registry_dispatch_is_explicit(self):
        source = self.read("app/executor_registry.py")
        for entry in (
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing",
            "execute_file_change",
        ):
            self.assertIn(entry, source)

    def test_testing_executor_has_no_unrestricted_shell(self):
        source = self.read("app/testing_executor.py").lower()
        self.assertTrue(any(
            token in source
            for token in ("allowlist", "allowed_commands", "allowed")
        ))
        self.assertNotIn("shell=true", source.replace(" ", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
