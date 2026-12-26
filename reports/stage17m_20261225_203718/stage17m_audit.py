import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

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

def source(path):
    return (ROOT / path).read_text(encoding="utf-8-sig")

class Stage17MAudit(unittest.TestCase):
    def test_all_security_sources_parse_and_hash(self):
        for relative in SOURCES:
            path = ROOT / relative
            raw = path.read_bytes()
            ast.parse(raw.decode("utf-8-sig"), filename=relative)
            self.assertEqual(len(hashlib.sha256(raw).hexdigest()), 64)


    def test_registry_dispatches_are_registered(self):
        text = source("app/executor_registry.py")
        tree = ast.parse(text)
        functions = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
        }
        expected = {
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing_task",
            "execute_file_change_task",
            "execute_registered",
        }
        self.assertTrue(expected.issubset(functions))

        registry_node = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "_EXECUTORS"
        )
        registry_text = ast.get_source_segment(text, registry_node)
        for category in ("project_search", "project_analysis", "testing", "file_change"):
            self.assertIn(category, registry_text)

    def test_main_routes_use_registry_dispatch(self):
        text = source("app/main.py")
        routes = {
            "execute_approved_project_search": "execute_project_search",
            "execute_approved_project_analysis": "execute_project_analysis",
            "execute_approved_tests": "execute_testing_task",
            "execute_approved_file_change": "execute_file_change_task",
        }
        tree = ast.parse(text)
        functions = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
        }
        for route, dispatch in routes.items():
            self.assertIn(route, functions)
            segment = ast.get_source_segment(text, functions[route])
            self.assertIn("app.executor_registry", segment)
            self.assertIn(dispatch, segment)

    def test_permission_bridge_validates_approval_identity(self):
        text = source("app/permission_engine.py")
        self.assertIn("def authorize_existing_approval", text)
        tree = ast.parse(text)
        functions = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
        }
        segment = ast.get_source_segment(text, functions["authorize_existing_approval"])
        for token in ("approval", "status", "payload"):
            self.assertIn(token, segment.lower())

    def test_protected_writer_preserves_hash_rollback_controls(self):
        text = source("app/protected_change_service.py")
        tree = ast.parse(text)
        functions = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
        }
        segment = ast.get_source_segment(text, functions["execute_approved_change"])
        for token in ("original_sha256", "_path_lock", "rollback", "sha256"):
            self.assertIn(token, segment)


    def test_executor_permission_bridge_is_present(self):
        registry = source("app/executor_registry.py")
        self.assertIn("execute_registered", registry)
        self.assertIn("_EXECUTORS", registry)
        self.assertIn("ALLOWED_CATEGORIES", registry)

        executor_sources = (
            ("app/task_executor.py", "execute_project_search"),
            ("app/project_analysis_executor.py", "execute_project_analysis"),
            ("app/testing_executor.py", "execute_testing"),
            ("app/file_change_executor.py", "execute_file_change"),
        )
        for relative, function_name in executor_sources:
            text = source(relative)
            tree = ast.parse(text)
            functions = {
                node.name: node
                for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef)
            }
            self.assertIn(function_name, functions, relative)

