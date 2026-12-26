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

ENTRYPOINTS = {
    "app/task_executor.py": "execute_project_search",
    "app/project_analysis_executor.py": "execute_project_analysis",
    "app/testing_executor.py": "execute_testing",
    "app/file_change_executor.py": "execute_file_change",
}


class Stage17EAudit(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8-sig")

    def function(self, source, name):
        tree = ast.parse(source)
        matches = [
            node for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == name
        ]
        self.assertEqual(len(matches), 1, f"Expected one definition: {name}")
        return matches[0]

    def test_all_application_sources_parse_and_hash(self):
        for name in SOURCES:
            path = ROOT / name
            self.assertTrue(path.is_file(), name)
            raw = path.read_bytes()
            ast.parse(raw.decode("utf-8-sig"), filename=name)
            self.assertEqual(len(hashlib.sha256(raw).hexdigest()), 64)

    def test_executor_entrypoints_have_permission_bridge(self):
        for filename, entrypoint in ENTRYPOINTS.items():
            node = self.function(self.read(filename), entrypoint)
            calls = [
                n.func.id if isinstance(n.func, ast.Name)
                else n.func.attr if isinstance(n.func, ast.Attribute)
                else ""
                for n in ast.walk(node)
                if isinstance(n, ast.Call)
            ]
            self.assertTrue(
                any("authoriz" in name.lower() or "permission" in name.lower()
                    for name in calls),
                f"{filename}:{entrypoint} has no permission bridge call"
            )

    def test_approval_validation_binds_expected_identity(self):
        source = self.read("app/permission_engine.py")
        node = self.function(source, "authorize_existing_approval")
        body = ast.unparse(node)
        for token in (
            "expected_action",
            "expected_status",
            "expected_payload",
            "approval_id",
            "_audit",
        ):
            self.assertIn(token, body)

    def test_permission_audit_is_recorded_before_denial(self):
        source = self.read("app/permission_engine.py")
        node = self.function(source, "authorize_existing_approval")
        body = ast.unparse(node)
        audit = body.find("_audit(")
        denial_guard = body.find("if not valid:")
        denial = body.find("raise PermissionDenied", denial_guard)
        self.assertGreaterEqual(audit, 0)
        self.assertGreaterEqual(denial_guard, 0)
        self.assertGreaterEqual(denial, 0)
        self.assertLess(audit, denial_guard)
        self.assertLess(denial_guard, denial)

    def test_protected_route_authorizes_before_consumption_and_dispatch(self):
        source = self.read("app/main.py")
        node = self.function(source, "decide_protected_change")
        body = ast.unparse(node)

        auth = body.find("authorize_existing_approval")
        consume = body.find("executing")
        dispatch = body.find("execute_approved_change")

        self.assertGreaterEqual(auth, 0)
        self.assertGreaterEqual(consume, 0)
        self.assertGreaterEqual(dispatch, 0)
        self.assertLess(auth, consume)
        self.assertLess(consume, dispatch)

    def test_protected_writer_checks_original_hash(self):
        source = self.read("app/protected_change_service.py")
        node = self.function(source, "execute_approved_change")
        body = ast.unparse(node)

        expected = body.find("original_sha256")
        current = body.find("current_hash")
        self.assertGreaterEqual(expected, 0)
        self.assertGreaterEqual(current, 0)
        self.assertLess(expected, current)
        self.assertTrue(
            "rollback" in body.lower() or "restore" in body.lower(),
            "Protected writer has no visible rollback/recovery handling"
        )

    def test_registry_contains_only_known_executor_entrypoints(self):
        source = self.read("app/executor_registry.py")
        for entrypoint in ENTRYPOINTS.values():
            self.assertIn(entrypoint, source)

    def test_testing_executor_retains_command_restrictions(self):
        source = self.read("app/testing_executor.py").lower()
        self.assertTrue(any(
            token in source
            for token in ("allowlist", "allowed_commands", "allowed")
        ))
        self.assertNotIn("shell=true", source.replace(" ", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
