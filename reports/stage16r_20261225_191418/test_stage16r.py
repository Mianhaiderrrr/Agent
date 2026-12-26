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

def read_source(name):
    return (ROOT / name).read_text(encoding="utf-8-sig")

def parse(name):
    source = read_source(name)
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

class Stage16RAudit(unittest.TestCase):
    def test_all_security_sources_parse(self):
        for name in SOURCES:
            with self.subTest(source=name):
                _, tree = parse(name)
                self.assertIsInstance(tree, ast.Module)

    def test_application_source_hashes_are_recorded(self):
        hashes = {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in SOURCES
        }
        self.assertEqual(len(hashes), len(SOURCES))
        self.assertTrue(all(len(value) == 64 for value in hashes.values()))
        report = Path(__file__).with_name("stage16r_source_hashes.txt")
        report.write_text(
            "\n".join(f"{value}  {name}" for name, value in hashes.items()) + "\n",
            encoding="utf-8"
        )

    def test_permission_engine_rejects_unknown_and_high_risk_categories(self):
        source, tree = parse("app/permission_engine.py")
        matches = functions(tree, "classify_action")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0])
        self.assertIn("POLICIES", segment)
        self.assertIn("PermissionDenied", segment)
        policy_node = next(
            n.value for n in tree.body
            if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "POLICIES" for t in n.targets)
        )
        policies = ast.literal_eval(policy_node)
        self.assertEqual(set(policies), {"read", "local_write", "protected_write", "external", "system"})
        self.assertTrue(policies["read"]["allowed"])
        self.assertTrue(policies["local_write"]["allowed"])
        self.assertTrue(policies["protected_write"]["allowed"])
        self.assertFalse(policies["external"]["allowed"])
        self.assertFalse(policies["system"]["allowed"])

    def test_permission_approval_is_exact_and_single_use(self):
        source, tree = parse("app/permission_engine.py")
        authorize = functions(tree, "authorize_action")
        self.assertEqual(len(authorize), 1)
        segment = ast.get_source_segment(source, authorize[0])
        for contract in (
            "details_hash", "expires_at", "consumed",
            "BEGIN IMMEDIATE", "rowcount", "approval_id"
        ):
            self.assertIn(contract, segment)

    def test_existing_approval_bridge_checks_identity_and_payload(self):
        source, tree = parse("app/permission_engine.py")
        matches = functions(tree, "authorize_existing_approval")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0])
        for contract in (
            "expected_action", "expected_status", "expected_payload",
            "approval_id", "details", "SELECT id, action, status, payload",
            "json.loads", 'row["action"]', 'row["status"]',
            "payload.get", "_audit", "PermissionDenied"
        ):
            self.assertIn(contract, segment)
        self.assertNotIn("consumed", segment)

    def test_executor_entrypoints_have_permission_bridge(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for filename, function_name in expected.items():
            _, tree = parse(filename)
            matches = functions(tree, function_name)
            self.assertEqual(len(matches), 1, filename)
            self.assertEqual(
                len(calls(matches[0], "authorize_existing_approval")), 1,
                filename
            )

    def test_protected_writer_has_single_authoritative_entrypoint(self):
        source, tree = parse("app/protected_change_service.py")
        writers = functions(tree, "execute_approved_change")
        self.assertEqual(len(writers), 1)
        self.assertTrue(source.strip())

        file_source, file_tree = parse("app/file_change_executor.py")
        executor = functions(file_tree, "execute_file_change")
        self.assertEqual(len(executor), 1)
        segment = ast.get_source_segment(file_source, executor[0])
        imports = [
            n for n in file_tree.body
            if isinstance(n, ast.ImportFrom)
            and n.module == "app.protected_change_service"
        ]
        self.assertTrue(any(
            a.name == "execute_approved_change"
            for n in imports for a in n.names
        ))
        self.assertIn("change_fn is None", segment)
        self.assertIn("change_fn = execute_approved_change", segment)
        self.assertTrue(calls(executor[0], "change_fn"))

    def test_direct_protected_route_keeps_permission_gate(self):
        _, tree = parse("app/main.py")
        route = functions(tree, "decide_protected_change")
        self.assertEqual(len(route), 1)
        self.assertEqual(len(calls(route[0], "authorize_existing_approval")), 1)
        self.assertEqual(len(calls(route[0], "execute_approved_change")), 1)

if __name__ == "__main__":
    unittest.main(verbosity=2)
