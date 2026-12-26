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

def parse(relative):
    text = read(relative)
    return text, ast.parse(text, filename=relative)

def funcs(tree):
    return {
        n.name: n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

class Stage17PAudit(unittest.TestCase):
    def test_security_sources_parse_and_hash(self):
        for relative in SOURCES:
            raw = (ROOT / relative).read_bytes()
            ast.parse(raw.decode("utf-8-sig"), filename=relative)
            self.assertEqual(len(hashlib.sha256(raw).hexdigest()), 64)

    def test_approval_validator_checks_primary_and_related_approval(self):
        text, tree = parse("app/permission_engine.py")
        functions = funcs(tree)
        self.assertIn("authorize_existing_approval", functions)
        body = ast.get_source_segment(text, functions["authorize_existing_approval"]).lower()
        for token in ("status", "payload", "approval"):
            self.assertIn(token, body)
        self.assertTrue("related" in body)

    def test_approval_consumption_uses_transaction_and_conditional_update(self):
        text, tree = parse("app/permission_engine.py")
        body = ast.get_source_segment(text, funcs(tree)["authorize_action"])
        self.assertIn("BEGIN IMMEDIATE", body)
        self.assertIn("consumed", body.lower())
        self.assertIn("rowcount", body.lower())

    def test_protected_writer_serializes_and_verifies_rollback(self):
        text, tree = parse("app/protected_change_service.py")
        body = ast.get_source_segment(text, funcs(tree)["execute_approved_change"])
        for token in ("_path_lock", "original_sha256", "rollback", "sha256"):
            self.assertIn(token, body)

    def test_registry_has_fixed_dispatch_surface(self):
        text, tree = parse("app/executor_registry.py")
        functions = funcs(tree)
        expected = {
            "execute_registered", "execute_project_search",
            "execute_project_analysis", "execute_testing_task",
            "execute_file_change_task",
        }
        self.assertTrue(expected.issubset(functions))
        mapping = next(
            n for n in ast.walk(tree)
            if isinstance(n, ast.AnnAssign)
            and isinstance(n.target, ast.Name)
            and n.target.id == "_EXECUTORS"
        )
        mapping_text = ast.get_source_segment(text, mapping)
        for category in ("project_search", "project_analysis", "testing", "file_change"):
            self.assertIn(category, mapping_text)

    def test_main_routes_dispatch_via_registry(self):
        text, tree = parse("app/main.py")
        functions = funcs(tree)
        routes = {
            "execute_approved_project_search": "execute_project_search",
            "execute_approved_project_analysis": "execute_project_analysis",
            "execute_approved_tests": "execute_testing_task",
            "execute_approved_file_change": "execute_file_change_task",
        }
        for route, dispatch in routes.items():
            body = ast.get_source_segment(text, functions[route])
            self.assertIn("app.executor_registry", body)
            self.assertIn(dispatch, body)

    def test_executor_functions_exist(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for relative, name in expected.items():
            _, tree = parse(relative)
            self.assertIn(name, funcs(tree))

    def test_authentication_and_security_middleware_exist(self):
        auth = read("app/local_auth.py")
        security = read("app/local_security.py")
        self.assertIn("LocalAuthenticationMiddleware", auth)
        self.assertIn("LocalBrowserSecurityMiddleware", security)
        _, tree = parse("app/local_auth.py")
        self.assertTrue({
            "init_auth", "create_session", "verify_session", "revoke_session"
        }.issubset(funcs(tree)))

    def test_no_unexpected_security_source_imports(self):
        for relative in SOURCES:
            _, tree = parse(relative)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.startswith("httpx"))
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        self.assertFalse(node.module.startswith("httpx"))

if __name__ == "__main__":
    unittest.main(verbosity=2)
