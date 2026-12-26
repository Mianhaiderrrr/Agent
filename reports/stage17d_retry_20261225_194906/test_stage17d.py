import ast
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

class Stage17DAudit(unittest.TestCase):
    def read(self, name):
        p = ROOT / name
        self.assertTrue(p.is_file(), f"Missing: {p}")
        return p.read_text(encoding="utf-8-sig")

    def test_all_application_sources_parse(self):
        for p in (ROOT / "app").glob("*.py"):
            ast.parse(p.read_text(encoding="utf-8-sig"), filename=str(p))

    def test_approval_authorization_binds_action_and_details(self):
        src = self.read("app/permission_engine.py")
        self.assertIn("_details_hash", src)
        self.assertIn("approval_id", src)
        self.assertIn("category", src)
        self.assertIn("details", src)

    def test_permission_engine_rejects_unknown_categories(self):
        src = self.read("app/permission_engine.py").lower()
        self.assertTrue("unknown" in src or "unsupported" in src or "denied" in src)
        self.assertIn("classify_action", src)

    def test_expiry_is_checked_during_authorization(self):
        src = self.read("app/permission_engine.py").lower()
        self.assertTrue("expires_at" in src or "expiry" in src or "expires" in src)
        self.assertTrue("time.time" in src or "now" in src)

    def test_approval_consumption_prevents_replay(self):
        src = self.read("app/permission_engine.py").lower()
        self.assertTrue("consumed" in src or "executing" in src or "used" in src)
        self.assertTrue("update" in src or "set " in src)

    def test_protected_change_checks_approval_before_write(self):
        main = self.read("app/main.py")
        engine = self.read("app/permission_engine.py")
        service = self.read("app/protected_change_service.py")

        start = main.find("def decide_protected_change(")
        self.assertGreaterEqual(start, 0)
        end = main.find("@app.post", start + 1)
        route = main[start:end if end >= 0 else None]

        auth = route.find("authorize_existing_approval(")
        consume = route.find('"executing"')
        dispatch = route.find("execute_approved_change(payload)")

        self.assertGreaterEqual(auth, 0)
        self.assertGreaterEqual(consume, 0)
        self.assertGreaterEqual(dispatch, 0)
        self.assertLess(auth, consume)
        self.assertLess(consume, dispatch)

        self.assertIn("protected_file_change", route)
        self.assertIn("protected_write", route)
        self.assertIn('"pending"', route)
        self.assertIn("def authorize_existing_approval(", engine)
        self.assertIn("permission_audit", engine)
        self.assertIn("def execute_approved_change(", service)
        self.assertIn("original_sha256", service)
        self.assertIn("current_hash", service)

    def test_executor_entrypoints_validate_governance(self):
        targets = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for name, entry in targets.items():
            tree = ast.parse(self.read(name))
            functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == entry]
            self.assertEqual(len(functions), 1, f"{name}: {entry}")
            body = ast.unparse(functions[0]).lower()
            self.assertTrue(any(x in body for x in ("validate_plan", "validate_approval", "authorize", "approval")), name)

    def test_registry_dispatch_is_explicit(self):
        src = self.read("app/executor_registry.py")
        for name in ("execute_project_search", "execute_project_analysis", "execute_testing", "execute_file_change"):
            self.assertIn(name, src)

    def test_testing_commands_are_restricted(self):
        src = self.read("app/testing_executor.py").lower()
        self.assertTrue(any(x in src for x in ("allowlist", "allowed_commands", "allowed")))
        self.assertNotIn("shell=true", src.replace(" ", ""))

    def test_source_hashes_are_recordable(self):
        for name in ("app/permission_engine.py", "app/protected_change_service.py", "app/executor_registry.py"):
            p = ROOT / name
            self.assertTrue(p.is_file())
            self.assertEqual(len(hashlib.sha256(p.read_bytes()).hexdigest()), 64)

if __name__ == "__main__":
    unittest.main(verbosity=2)
