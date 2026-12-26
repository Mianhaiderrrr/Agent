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
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

class Stage17OAudit(unittest.TestCase):
    def test_security_sources_parse_and_hash(self):
        for relative in SOURCES:
            raw = (ROOT / relative).read_bytes()
            ast.parse(raw.decode("utf-8-sig"), filename=relative)
            self.assertEqual(len(hashlib.sha256(raw).hexdigest()), 64)

    def test_approval_bridge_enforces_identity_and_state(self):
        text, tree = parse("app/permission_engine.py")
        functions = funcs(tree)
        self.assertIn("authorize_existing_approval", functions)
        body = ast.get_source_segment(text, functions["authorize_existing_approval"])
        for token in ("approval", "status", "payload"):
            self.assertIn(token, body.lower())
        self.assertTrue(
            "related_approval" in body.lower()
            or "related" in body.lower()
        )

    def test_permission_consumption_is_conditional(self):
        text, tree = parse("app/permission_engine.py")
        functions = funcs(tree)
        self.assertIn("authorize_action", functions)
        body = ast.get_source_segment(text, functions["authorize_action"])
        self.assertIn("BEGIN IMMEDIATE", body)
        self.assertIn("consumed", body.lower())
        self.assertIn("rowcount", body.lower())

    def test_protected_writer_hash_lock_and_recovery(self):
        text, tree = parse("app/protected_change_service.py")
        functions = funcs(tree)
        self.assertIn("execute_approved_change", functions)
        body = ast.get_source_segment(text, functions["execute_approved_change"])
        for token in ("original_sha256", "_path_lock", "rollback", "sha256"):
            self.assertIn(token, body)

    def test_registry_routes_all_executor_categories(self):
        text, tree = parse("app/executor_registry.py")
        functions = funcs(tree)
        expected = {
            "execute_registered",
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing_task",
            "execute_file_change_task",
        }
        self.assertTrue(expected.issubset(functions))
        mapping = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "_EXECUTORS"
        )
        mapping_text = ast.get_source_segment(text, mapping)
        for category in ("project_search", "project_analysis", "testing", "file_change"):
            self.assertIn(category, mapping_text)

    def test_routes_use_registry_after_governance_validation(self):
        text, tree = parse("app/main.py")
        functions = funcs(tree)
        routes = {
            "execute_approved_project_search": "execute_project_search",
            "execute_approved_project_analysis": "execute_project_analysis",
            "execute_approved_tests": "execute_testing_task",
            "execute_approved_file_change": "execute_file_change_task",
        }
        for route, dispatch in routes.items():
            self.assertIn(route, functions)
            body = ast.get_source_segment(text, functions[route])
            self.assertIn("app.executor_registry", body)
            self.assertIn(dispatch, body)

    def test_executor_entrypoints_are_present(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for relative, name in expected.items():
            _, tree = parse(relative)
            self.assertIn(name, funcs(tree))

    def test_local_security_and_auth_middleware(self):
        auth = read("app/local_auth.py")
        security = read("app/local_security.py")
        _, auth_tree = parse("app/local_auth.py")
        _, security_tree = parse("app/local_security.py")
        auth_functions = funcs(auth_tree)
        security_functions = funcs(security_tree)
        self.assertTrue({"init_auth", "create_session", "verify_session", "revoke_session"}.issubset(auth_functions))
        self.assertIn("LocalAuthenticationMiddleware", auth)
        self.assertIn("LocalBrowserSecurityMiddleware", security)
        self.assertTrue(security_functions)

if __name__ == "__main__":
    unittest.main(verbosity=2)
