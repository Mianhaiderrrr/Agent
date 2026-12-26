import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FILES = {
    "permission": "app/permission_engine.py",
    "search": "app/task_executor.py",
    "analysis": "app/project_analysis_executor.py",
    "testing": "app/testing_executor.py",
    "file_change": "app/file_change_executor.py",
    "main": "app/main.py",
}

def load(relative):
    path = ROOT / relative
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    return source, ast.parse(source, filename=relative), raw

def function(tree, name):
    matches = [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    ]
    if len(matches) != 1:
        raise AssertionError(f"{name}: expected one definition, got {len(matches)}")
    return matches[0]

def calls(node, name):
    return [
        item for item in ast.walk(node)
        if isinstance(item, ast.Call)
        and (
            isinstance(item.func, ast.Name) and item.func.id == name
            or isinstance(item.func, ast.Attribute) and item.func.attr == name
        )
    ]

def literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None

def positional_string(call, index):
    if len(call.args) <= index:
        return None
    return literal(call.args[index])

class Stage16QAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.loaded = {key: load(value) for key, value in FILES.items()}

    def test_all_security_sources_parse(self):
        for key, (_, tree, _) in self.loaded.items():
            with self.subTest(file=key):
                self.assertIsInstance(tree, ast.Module)

    def test_approval_bridge_validates_database_row(self):
        _, tree, _ = self.loaded["permission"]
        node = function(tree, "authorize_existing_approval")
        source = ast.get_source_segment(
            self.loaded["permission"][0], node
        )
        self.assertIn('SELECT id, action, status, payload FROM approvals', source)
        self.assertIn('row["action"]', source)
        self.assertIn('row["status"]', source)
        self.assertIn('json.loads(row["payload"])', source)
        self.assertIn('payload.get(key) == value', source)

    def test_executor_permission_categories_are_exact(self):
        expected = {
            "search": ("execute_project_search", "read"),
            "analysis": ("execute_project_analysis", "read"),
            "testing": ("execute_testing", "local_write"),
            "file_change": ("execute_file_change", "protected_write"),
        }
        function_names = {
            "search": "execute_project_search",
            "analysis": "execute_project_analysis",
            "testing": "execute_testing",
            "file_change": "execute_file_change",
        }
        for key, pair in expected.items():
            _, tree, _ = self.loaded[key]
            node = function(tree, function_names[key])
            bridge = calls(node, "authorize_existing_approval")
            self.assertEqual(len(bridge), 1, key)
            self.assertEqual(positional_string(bridge[0], 1), pair[0], key)
            self.assertEqual(positional_string(bridge[0], 2), pair[1], key)

    def test_permission_bridge_precedes_execution_reservation(self):
        function_names = {
            "search": "execute_project_search",
            "analysis": "execute_project_analysis",
            "testing": "execute_testing",
            "file_change": "execute_file_change",
        }
        for key, name in function_names.items():
            _, tree, _ = self.loaded[key]
            node = function(tree, name)
            bridge = calls(node, "authorize_existing_approval")
            self.assertEqual(len(bridge), 1, key)

            bridge_line = bridge[0].lineno
            reservation_lines = []
            for item in ast.walk(node):
                if not isinstance(item, ast.Call):
                    continue
                if isinstance(item.func, ast.Attribute):
                    method = item.func.attr
                    if method == "execute" and item.args:
                        sql = literal(item.args[0])
                        if isinstance(sql, str) and (
                            "UPDATE tasks SET status" in sql
                            or "UPDATE approvals SET status" in sql
                        ):
                            reservation_lines.append(item.lineno)

            self.assertTrue(reservation_lines, key)
            self.assertLess(bridge_line, min(reservation_lines), key)

    def test_file_change_binds_both_approvals(self):
        _, tree, _ = self.loaded["file_change"]
        node = function(tree, "execute_file_change")
        bridge = calls(node, "authorize_existing_approval")
        self.assertEqual(len(bridge), 1)
        call = bridge[0]
        keywords = {item.arg: item.value for item in call.keywords}
        self.assertIn("related_approval", keywords)
        related = ast.get_source_segment(
            self.loaded["file_change"][0], keywords["related_approval"]
        )
        for required in ('"id"', '"action"', '"status"', '"payload"'):
            self.assertIn(required, related)

    def test_file_change_keeps_injected_single_writer(self):
        source, tree, _ = self.loaded["file_change"]
        node = function(tree, "execute_file_change")
        self.assertIn("change_fn = execute_approved_change",
                      ast.get_source_segment(source, node))
        self.assertEqual(len(calls(node, "execute_approved_change")), 0)
        injected = [
            item for item in ast.walk(node)
            if isinstance(item, ast.Call)
            and isinstance(item.func, ast.Name)
            and item.func.id == "change_fn"
        ]
        self.assertEqual(len(injected), 1)
        self.assertEqual(len(injected[0].args), 1)

    def test_testing_execution_is_fixed_allowlist(self):
        source, tree, _ = self.loaded["testing"]
        node = function(tree, "execute_testing")
        segment = ast.get_source_segment(source, node)

        commands = [
            item for item in ast.walk(node)
            if isinstance(item, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "command"
                    for target in item.targets)
        ]
        self.assertEqual(len(commands), 1)
        command = commands[0].value
        self.assertIsInstance(command, ast.List)
        self.assertEqual(len(command.elts), 4)
        self.assertIsInstance(command.elts[0], ast.Attribute)
        self.assertEqual(command.elts[0].attr, "executable")
        self.assertEqual(ast.literal_eval(command.elts[1]), "-m")
        self.assertEqual(ast.literal_eval(command.elts[2]), "unittest")
        self.assertIsInstance(command.elts[3], ast.Starred)
        self.assertIsInstance(command.elts[3].value, ast.Name)
        self.assertEqual(command.elts[3].value.id, "TEST_MODULES")

        self.assertIn("timeout=180", segment)
        self.assertIn("check=False", segment)
        self.assertNotIn("shell=True", segment)
        self.assertIn('"approved_unittest_allowlist"', segment)


    def test_direct_protected_write_authorizes_before_reservation(self):
        source, tree, _ = self.loaded["main"]
        node = function(tree, "decide_protected_change")
        bridges = calls(node, "authorize_existing_approval")
        self.assertEqual(len(bridges), 1)
        bridge = bridges[0]

        updates = []
        for item in ast.walk(node):
            if not (isinstance(item, ast.Call)
                    and isinstance(item.func, ast.Attribute)
                    and item.func.attr == "execute" and item.args):
                continue
            sql = literal(item.args[0])
            if not isinstance(sql, str) or "UPDATE approvals SET status" not in sql:
                continue
            if "status='pending'" not in sql:
                continue
            if any(isinstance(value, ast.Constant) and value.value == "executing"
                   for arg in item.args[1:] for value in ast.walk(arg)):
                updates.append(item)

        self.assertEqual(len(updates), 1)
        self.assertLess(bridge.lineno, updates[0].lineno)
        writers = calls(node, "execute_approved_change")
        self.assertEqual(len(writers), 1)
        self.assertGreater(writers[0].lineno, bridge.lineno)


    def test_application_source_hashes_are_recorded(self):
        for key, relative in FILES.items():
            raw = self.loaded[key][2]
            digest = hashlib.sha256(raw).hexdigest()
            with self.subTest(file=key):
                self.assertEqual(len(digest), 64)
                if relative.endswith(("testing_executor.py", "file_change_executor.py")):
                    self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))

if __name__ == "__main__":
    unittest.main(verbosity=2)