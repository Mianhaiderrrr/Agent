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
    "app/dependency_graph.py",
    "app/dependency_intelligence.py",
    "app/local_auth.py",
    "app/local_security.py",
]

def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8-sig")

def functions(relative):
    text = read(relative)
    tree = ast.parse(text, filename=relative)
    return text, {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

class Stage17NAudit(unittest.TestCase):
    def test_sources_parse_and_hash(self):
        for relative in SOURCES:
            raw = (ROOT / relative).read_bytes()
            ast.parse(raw.decode("utf-8-sig"), filename=relative)
            self.assertEqual(len(hashlib.sha256(raw).hexdigest()), 64)

    def test_approval_validation_and_consumption(self):
        text, funcs = functions("app/permission_engine.py")
        self.assertIn("authorize_existing_approval", funcs)
        self.assertIn("authorize_action", funcs)
        validator = ast.get_source_segment(text, funcs["authorize_existing_approval"])
        consumer = ast.get_source_segment(text, funcs["authorize_action"])
        for token in ("status", "payload", "approval"):
            self.assertIn(token, validator.lower())
        self.assertIn("BEGIN IMMEDIATE", consumer)
        self.assertIn("rowcount", consumer.lower())

    def test_protected_change_hash_lock_and_rollback(self):
        text, funcs = functions("app/protected_change_service.py")
        self.assertIn("execute_approved_change", funcs)
        body = ast.get_source_segment(text, funcs["execute_approved_change"])
        for token in ("original_sha256", "_path_lock", "rollback", "sha256"):
            self.assertIn(token, body)

    def test_registry_dispatch_mapping(self):
        text, funcs = functions("app/executor_registry.py")
        self.assertTrue({
            "execute_registered",
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing_task",
            "execute_file_change_task",
        }.issubset(funcs))
        tree = ast.parse(text)
        assignment = next(
            n for n in ast.walk(tree)
            if isinstance(n, ast.AnnAssign)
            and isinstance(n.target, ast.Name)
            and n.target.id == "_EXECUTORS"
        )
        mapping = ast.get_source_segment(text, assignment)
        for category in ("project_search", "project_analysis", "testing", "file_change"):
            self.assertIn(category, mapping)

    def test_main_routes_dispatch_through_registry(self):
        text, funcs = functions("app/main.py")
        routes = {
            "execute_approved_project_search": "execute_project_search",
            "execute_approved_project_analysis": "execute_project_analysis",
            "execute_approved_tests": "execute_testing_task",
            "execute_approved_file_change": "execute_file_change_task",
        }
        for route, dispatch in routes.items():
            self.assertIn(route, funcs)
            body = ast.get_source_segment(text, funcs[route])
            self.assertIn("app.executor_registry", body)
            self.assertIn(dispatch, body)

    def test_executor_entrypoints_exist(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for relative, name in expected.items():
            _, funcs = functions(relative)
            self.assertIn(name, funcs)

    def test_security_middleware_and_auth_entrypoints(self):
        auth_text, auth = functions("app/local_auth.py")
        security_text, security = functions("app/local_security.py")

        self.assertTrue({"init_auth", "create_session", "revoke_session"}.issubset(auth))
        self.assertIn("LocalAuthenticationMiddleware", auth_text)
        self.assertIn("LocalBrowserSecurityMiddleware", security_text)

        self.assertIn("verify_session", auth)
        self.assertIn("cookie_token", auth)
if __name__ == "__main__":
    unittest.main(verbosity=2)
