import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FILES = [
    "app/main.py",
    "app/permission_engine.py",
    "app/protected_change_service.py",
    "app/file_change_executor.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
]

EXECUTORS = {
    "app/file_change_executor.py": ["execute_file_change"],
    "app/task_executor.py": ["execute_project_search"],
    "app/project_analysis_executor.py": ["execute_project_analysis"],
    "app/testing_executor.py": ["execute_testing"],
}

def load(relative):
    path = ROOT / relative
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    return text, ast.parse(text, filename=relative), hashlib.sha256(raw).hexdigest()

def find_function(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"Missing function: {name}")

def segment(text, node):
    lines = text.splitlines()
    return "\n".join(lines[node.lineno - 1:node.end_lineno])

class Stage17KAudit(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.sources = {p: load(p) for p in FILES}

    def test_all_security_sources_parse_and_hash(self):
        self.assertEqual(len(self.sources), len(FILES))
        for relative, (_, tree, digest) in self.sources.items():
            self.assertEqual(len(digest), 64)
            self.assertIsInstance(tree, ast.Module)

    def test_executor_entrypoints_exist(self):
        for relative, names in EXECUTORS.items():
            tree = self.sources[relative][1]
            for name in names:
                find_function(tree, name)

    def test_permission_bridge_is_present_in_executor_paths(self):
        bridge_text, bridge_tree, _ = self.sources["app/permission_engine.py"]
        bridge = find_function(bridge_tree, "authorize_action")
        bridge_segment = segment(bridge_text, bridge)
        self.assertIn("BEGIN IMMEDIATE", bridge_segment)
        self.assertIn("PermissionDenied", bridge_segment)

        for relative, names in EXECUTORS.items():
            text, tree, _ = self.sources[relative]
            for name in names:
                node = find_function(tree, name)
                body = segment(text, node)
                self.assertTrue(
                    "authorize_action(" in body or
                    "execute_approved_change(" in body or
                    "authorize_existing_approval(" in body,
                    f"{relative}:{name} has no visible permission bridge"
                )

    def test_protected_writer_has_hash_and_lock_checks(self):
        text, tree, _ = self.sources["app/protected_change_service.py"]
        node = find_function(tree, "execute_approved_change")
        body = segment(text, node)
        self.assertIn("_path_lock(relative)", body)
        self.assertIn("expected_hash", body)
        self.assertIn("current_hash", body)
        self.assertIn("rollback_verified", body)

    def test_main_routes_reference_permission_validation(self):
        text, tree, _ = self.sources["app/main.py"]
        required = [
            "decide_protected_change",
            "execute_approved_project_search",
            "execute_approved_project_analysis",
            "execute_approved_tests",
            "execute_approved_file_change",
        ]
        for name in required:
            node = find_function(tree, name)
            body = segment(text, node)
            self.assertTrue(
                "authorize_existing_approval(" in body or
                "authorize_action(" in body or
                "execute_file_change(" in body or
                "execute_project_search(" in body or
                "execute_project_analysis(" in body or
                "execute_testing(" in body or
                "execute_testing_task(" in body or
                "execute_file_change_task(" in body,
                f"{name} has no visible authorization/executor handoff"
            )

if __name__ == "__main__":
    unittest.main(verbosity=2)
