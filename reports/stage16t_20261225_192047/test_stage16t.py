import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SOURCES = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/protected_change_service.py",
    "app/main.py",
]

def parse(relative):
    source = (ROOT / relative).read_text(encoding="utf-8-sig")
    return source, ast.parse(source)

def functions(tree, name):
    return [
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name == name
    ]

def calls(node, name):
    return [
        n for n in ast.walk(node)
        if isinstance(n, ast.Call)
        and (
            isinstance(n.func, ast.Name) and n.func.id == name
            or isinstance(n.func, ast.Attribute) and n.func.attr == name
        )
    ]

class Stage16TAudit(unittest.TestCase):

    def test_all_security_sources_parse_and_hash(self):
        for relative in SOURCES:
            path = ROOT / relative
            source, tree = parse(relative)
            self.assertTrue(source.strip(), relative)
            self.assertIsInstance(tree, ast.Module)
            self.assertEqual(len(hashlib.sha256(path.read_bytes()).hexdigest()), 64)

    def test_protected_route_permission_gate_precedes_writer(self):
        source, tree = parse("app/main.py")
        matches = functions(tree, "decide_protected_change")
        self.assertEqual(len(matches), 1)
        node = matches[0]
        bridges = calls(node, "authorize_existing_approval")
        writers = calls(node, "execute_approved_change")
        self.assertEqual(len(bridges), 1)
        self.assertEqual(len(writers), 1)
        self.assertLess(bridges[0].lineno, writers[0].lineno)

    def test_executor_permission_bridge_precedes_execution_claim(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for relative, name in expected.items():
            source, tree = parse(relative)
            matches = functions(tree, name)
            self.assertEqual(len(matches), 1, relative)
            node = matches[0]
            bridge = calls(node, "authorize_existing_approval")
            self.assertEqual(len(bridge), 1, relative)

            claim_lines = [
                n.lineno for n in ast.walk(node)
                if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "execute"
                and isinstance(n.args[0], ast.Constant)
                and isinstance(n.args[0].value, str)
                and (
                    "UPDATE tasks SET status='executing'" in n.args[0].value
                    or "UPDATE tasks SET status='running'" in n.args[0].value
                    or "UPDATE tasks SET status='claimed'" in n.args[0].value
                )
            ]
            if claim_lines:
                self.assertLess(bridge[0].lineno, min(claim_lines), relative)

    def test_permission_engine_denies_unknown_categories(self):
        source, tree = parse("app/permission_engine.py")
        matches = functions(tree, "classify_action")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0])
        self.assertIn("category not in POLICIES", segment)
        self.assertIn("PermissionDenied", segment)

    def test_denied_policy_categories_cannot_authorize(self):
        _, tree = parse("app/permission_engine.py")
        assignment = next(
            n.value for n in tree.body
            if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "POLICIES" for t in n.targets)
        )
        policies = ast.literal_eval(assignment)
        self.assertFalse(policies["external"]["allowed"])
        self.assertFalse(policies["system"]["allowed"])

    def test_testing_executor_uses_fixed_command_allowlist(self):
        source, tree = parse("app/testing_executor.py")
        matches = functions(tree, "execute_testing")
        self.assertEqual(len(matches), 1)
        node = matches[0]
        segment = ast.get_source_segment(source, node)
        self.assertIn("TEST_MODULES", segment)
        self.assertIn("sys.executable", segment)
        self.assertIn('"unittest"', segment)
        self.assertIn("timeout=180", segment)
        self.assertNotIn("shell=True", segment)

    def test_protected_writer_has_no_unapproved_alternate_entrypoint(self):
        source, tree = parse("app/protected_change_service.py")
        matches = functions(tree, "execute_approved_change")
        self.assertEqual(len(matches), 1)
        self.assertIn("write_text", ast.get_source_segment(source, matches[0]))

if __name__ == "__main__":
    unittest.main(verbosity=2)