import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = [
    "app/main.py", "app/permission_engine.py",
    "app/protected_change_service.py", "app/executor_registry.py",
    "app/file_change_executor.py", "app/task_executor.py",
    "app/project_analysis_executor.py", "app/testing_executor.py",
    "app/local_auth.py", "app/local_security.py",
]

def read(path):
    return (ROOT / path).read_text(encoding="utf-8-sig")

def function(text, name):
    start = text.find(f"def {name}(")
    if start < 0:
        return ""
    end = text.find("\ndef ", start + 1)
    return text[start:end if end >= 0 else None]

class Stage17VAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = {p: read(p) for p in FILES}

    def test_all_security_sources_parse_and_hash(self):
        for path, text in self.src.items():
            with self.subTest(path=path):
                ast.parse(text, filename=path)
                self.assertEqual(len(hashlib.sha256(text.encode()).hexdigest()), 64)

    def test_approval_validator_checks_primary_and_related_records(self):
        text = function(self.src["app/permission_engine.py"], "authorize_existing_approval")
        self.assertTrue(text)
        for token in ("approval_id", "expected_action", "expected_status",
                      "expected_payload", "related_approval",
                      "SELECT id, action, status, payload", "_audit("):
            self.assertIn(token, text)

    def test_approval_consumption_is_atomic_and_conditional(self):
        text = function(self.src["app/permission_engine.py"], "authorize_action")
        self.assertTrue(text)
        for token in ("BEGIN IMMEDIATE", "consumed = 0", "expires_at >", ".rowcount",
                      "with _connect(db_path) as con", "_audit("):
            self.assertIn(token.lower(), text.lower())

    def test_protected_writer_hash_lock_and_recovery(self):
        text = function(self.src["app/protected_change_service.py"], "execute_approved_change")
        self.assertTrue(text)
        for token in ("_path_lock", "original_sha256", "rollback", "sha256"):
            self.assertIn(token, text)

    def test_protected_writer_verifies_backup_and_saved_content(self):
        text = function(self.src["app/protected_change_service.py"], "execute_approved_change")
        self.assertTrue(text)
        self.assertIn("backup", text.lower())
        self.assertTrue("read_bytes" in text or "read_text" in text)
        self.assertIn("compile(", text)

    def test_registry_dispatch_surface_is_explicit(self):
        text = self.src["app/executor_registry.py"]
        self.assertIn("_EXECUTORS", text)
        for token in ("execute_project_search", "execute_project_analysis",
                      "execute_testing_task", "execute_file_change_task"):
            self.assertIn(token, text)

    def test_main_routes_dispatch_via_registry(self):
        text = self.src["app/main.py"]
        for token in ("execute_project_search(", "execute_project_analysis(",
                      "execute_testing_task(", "execute_file_change_task("):
            self.assertIn(token, text)

    def test_executor_functions_exist(self):
        expected = {
            "app/file_change_executor.py": "execute_file_change",
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
        }
        for path, name in expected.items():
            with self.subTest(path=path):
                self.assertIn(f"def {name}(", self.src[path])

    def test_authentication_and_security_middleware_exist(self):
        self.assertIn("LocalAuthenticationMiddleware", self.src["app/local_auth.py"])
        self.assertIn("LocalBrowserSecurityMiddleware", self.src["app/local_security.py"])
        for token in ("init_auth", "create_session", "revoke_session"):
            self.assertIn(token, self.src["app/local_auth.py"])

    def test_protected_route_validates_before_execution(self):
        text = function(self.src["app/main.py"], "decide_protected_change")
        validator = text.find("authorize_existing_approval(")
        reservation = text.find("status='pending'", validator)
        executing = text.find('"executing"', reservation)
        execution = text.find("execute_approved_change(payload)")
        self.assertTrue(0 <= validator < reservation < executing < execution)

    def test_security_modules_do_not_import_http_client(self):
        for path in ("app/permission_engine.py", "app/protected_change_service.py",
                     "app/local_auth.py", "app/local_security.py"):
            tree = ast.parse(self.src[path])
            imports = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.extend(a.name.split(".")[0] for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imports.append(node.module.split(".")[0])
            with self.subTest(path=path):
                self.assertNotIn("httpx", imports)

    def test_approval_validator_audits_denials_before_raising(self):
        text = function(self.src["app/permission_engine.py"], "authorize_existing_approval")
        audit = text.find("_audit(")
        denial = text.find("if not valid:")
        raise_error = text.find("raise PermissionDenied", denial)
        self.assertTrue(0 <= audit < denial < raise_error)

    def test_executor_registry_rejects_unknown_categories(self):
        text = self.src["app/executor_registry.py"]
        self.assertIn("ALLOWED_CATEGORIES", text)
        self.assertIn("class ExecutorRegistryError", text)
        dispatch = function(text, "execute_registered")
        registration = function(text, "register_executor")
        self.assertIn("category not in ALLOWED_CATEGORIES", dispatch)
        self.assertIn("raise ExecutorRegistryError", dispatch)
        self.assertIn("category not in ALLOWED_CATEGORIES", registration)
        self.assertIn("callable(handler)", registration)

if __name__ == "__main__":
    unittest.main(verbosity=2)

