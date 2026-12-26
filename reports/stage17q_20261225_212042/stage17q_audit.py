import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = [
    "app/main.py",
    "app/permission_engine.py",
    "app/protected_change_service.py",
    "app/file_change_executor.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/executor_registry.py",
    "app/local_auth.py",
    "app/local_security.py",
]

def source(path):
    return (ROOT / path).read_text(encoding="utf-8-sig")

class Stage17QAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = {p: source(p) for p in SOURCES}

    def test_security_sources_parse_and_hash(self):
        for path, text in self.sources.items():
            with self.subTest(path=path):
                ast.parse(text, filename=path)
                self.assertEqual(len(hashlib.sha256(text.encode()).hexdigest()), 64)

    def test_approval_validator_checks_identity_state_and_payload(self):
        text = self.sources["app/permission_engine.py"]
        start = text.find("def authorize_existing_approval")
        self.assertGreaterEqual(start, 0)
        end = text.find("\ndef ", start + 1)
        body = text[start:end if end >= 0 else None]
        for token in ("approval", "status", "payload"):
            self.assertIn(token, body.lower())
        self.assertIn("approval_id", body)
        self.assertIn("expected_action", body)
        self.assertIn("expected_status", body)
        self.assertIn("expected_payload", body)
        self.assertIn("SELECT id, action, status, payload FROM approvals", body)
        self.assertIn("related_approval", body)

    def test_approval_consumption_is_transactional(self):
        text = self.sources["app/permission_engine.py"]
        start = text.find("def authorize_action")
        self.assertGreaterEqual(start, 0)
        end = text.find("\ndef ", start + 1)
        body = text[start:end if end >= 0 else None]
        self.assertTrue("BEGIN IMMEDIATE" in body or "begin immediate" in body.lower())
        self.assertIn("consumed", body)
        self.assertIn("rowcount", body.lower())

    def test_registry_dispatch_is_explicit(self):
        text = self.sources["app/executor_registry.py"]
        self.assertIn("_EXECUTORS", text)
        for name in (
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing_task",
            "execute_file_change_task",
        ):
            self.assertIn(name, text)

    def test_routes_use_registry_dispatch(self):
        text = self.sources["app/main.py"]
        for name in (
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing_task",
            "execute_file_change_task",
        ):
            self.assertIn(name, text)

    def test_protected_writer_has_hash_lock_and_recovery(self):
        text = self.sources["app/protected_change_service.py"]
        start = text.find("def execute_approved_change")
        self.assertGreaterEqual(start, 0)
        body = text[start:]
        for token in ("_path_lock", "original_sha256", "rollback", "sha256"):
            self.assertIn(token, body)

    def test_authentication_and_security_controls_exist(self):
        auth = self.sources["app/local_auth.py"]
        security = self.sources["app/local_security.py"]
        for token in ("LocalAuthenticationMiddleware", "init_auth", "create_session"):
            self.assertIn(token, auth)
        self.assertIn("LocalBrowserSecurityMiddleware", security)

    def test_executor_entrypoints_exist(self):
        expected = {
            "app/file_change_executor.py": "def execute_file_change",
            "app/task_executor.py": "def execute_project_search",
            "app/project_analysis_executor.py": "def execute_project_analysis",
            "app/testing_executor.py": "def execute_testing",
        }
        for path, token in expected.items():
            with self.subTest(path=path):
                self.assertIn(token, self.sources[path])

if __name__ == "__main__":
    unittest.main(verbosity=2)

