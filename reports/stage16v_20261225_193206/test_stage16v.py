import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def parse(relative):
    raw = (ROOT / relative).read_bytes()
    source = raw.decode("utf-8-sig")
    return source, ast.parse(source, filename=relative), hashlib.sha256(raw).hexdigest()

def funcs(tree, name):
    return [
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name == name
    ]

def named_calls(node, name):
    return [
        n for n in ast.walk(node)
        if isinstance(n, ast.Call)
        and (
            isinstance(n.func, ast.Name) and n.func.id == name
            or isinstance(n.func, ast.Attribute) and n.func.attr == name
        )
    ]

class Stage16VAudit(unittest.TestCase):
    def test_executor_sources_parse_and_hash(self):
        for relative in (
            "app/task_executor.py",
            "app/project_analysis_executor.py",
            "app/testing_executor.py",
            "app/file_change_executor.py",
            "app/protected_change_service.py",
            "app/permission_engine.py",
            "app/task_governance.py",
        ):
            source, tree, digest = parse(relative)
            self.assertTrue(source.strip(), relative)
            self.assertIsInstance(tree, ast.Module)
            self.assertEqual(len(digest), 64)

    def test_executor_entrypoints_are_unique(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for relative, name in expected.items():
            _, tree, _ = parse(relative)
            self.assertEqual(len(funcs(tree, name)), 1, relative)

    def test_permission_bridge_precedes_task_reservation(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for relative, name in expected.items():
            source, tree, _ = parse(relative)
            node = funcs(tree, name)[0]
            bridge = named_calls(node, "authorize_existing_approval")
            self.assertEqual(len(bridge), 1, relative)

            reservation_lines = [
                n.lineno for n in ast.walk(node)
                if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "execute"
                and n.args
                and isinstance(n.args[0], ast.Constant)
                and isinstance(n.args[0].value, str)
                and (
                    "UPDATE tasks SET status='executing'" in n.args[0].value
                    or "UPDATE tasks SET status='running'" in n.args[0].value
                    or "UPDATE tasks SET status='claimed'" in n.args[0].value
                    or "UPDATE tasks SET status=?" in n.args[0].value
                )
            ]
            if reservation_lines:
                self.assertLess(bridge[0].lineno, min(reservation_lines), relative)

    def test_file_change_writer_is_injected_and_called(self):
        source, tree, _ = parse("app/file_change_executor.py")
        node = funcs(tree, "execute_file_change")[0]
        self.assertIn(
            "from app.protected_change_service import execute_approved_change",
            source
        )
        self.assertTrue(any(
            isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "change_fn"
                    for t in n.targets)
            and isinstance(n.value, ast.Name)
            and n.value.id == "execute_approved_change"
            for n in ast.walk(node)
        ))
        self.assertTrue(named_calls(node, "change_fn"))

    def test_protected_writer_has_serialized_path_lock(self):
        _, tree, _ = parse("app/protected_change_service.py")
        node = funcs(tree, "execute_approved_change")[0]
        self.assertTrue(named_calls(node, "_path_lock"))

    def test_protected_writer_verifies_original_hash(self):
        source, tree, _ = parse("app/protected_change_service.py")
        node = funcs(tree, "execute_approved_change")[0]
        segment = ast.get_source_segment(source, node)
        self.assertIn("expected_hash", segment)
        self.assertIn("current_hash", segment)
        self.assertIn("current_hash.lower() != expected_hash.lower()", segment)

    def test_protected_writer_verifies_rollback(self):
        source, tree, _ = parse("app/protected_change_service.py")
        node = funcs(tree, "execute_approved_change")[0]
        segment = ast.get_source_segment(source, node)
        self.assertIn("protection_manager.rollback", segment)
        self.assertIn("restored_hash.lower() == current_hash.lower()", segment)

if __name__ == "__main__":
    unittest.main(verbosity=2)
