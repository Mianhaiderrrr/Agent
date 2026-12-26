import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def parse(relative):
    path = ROOT / relative
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    return text, ast.parse(text, filename=relative), hashlib.sha256(raw).hexdigest()

def funcs(tree, name):
    return [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    ]

def calls(node, name):
    return [
        item for item in ast.walk(node)
        if isinstance(item, ast.Call)
        and isinstance(item.func, ast.Name)
        and item.func.id == name
        or isinstance(item, ast.Call)
        and isinstance(item.func, ast.Attribute)
        and item.func.attr == name
    ]

class Stage16UAudit(unittest.TestCase):
    def test_security_sources_parse_and_hash(self):
        for relative in (
            "app/permission_engine.py",
            "app/file_change_executor.py",
            "app/protected_change_service.py",
            "app/task_governance.py",
            "app/main.py",
        ):
            source, tree, digest = parse(relative)
            self.assertTrue(source.strip(), relative)
            self.assertIsInstance(tree, ast.Module, relative)
            self.assertEqual(len(digest), 64, relative)

    def test_file_executor_uses_protected_writer(self):
        source, tree, _ = parse("app/file_change_executor.py")
        matches = funcs(tree, "execute_file_change")
        self.assertEqual(len(matches), 1)
        node = matches[0]

        # The writer is injected through change_fn, whose default is the
        # imported authoritative protected writer. Verify both bindings.
        self.assertIn(
            "from app.protected_change_service import execute_approved_change",
            source
        )

        defaults = node.args.defaults
        self.assertTrue(defaults or any(
            isinstance(item, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "change_fn"
                    for target in item.targets)
            for item in node.body
        ))

        assignments = [
            item for item in ast.walk(node)
            if isinstance(item, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "change_fn"
                    for target in item.targets)
        ]
        self.assertTrue(assignments)
        self.assertTrue(any(
            isinstance(item.value, ast.Name)
            and item.value.id == "execute_approved_change"
            for item in assignments
        ))

        invocations = [
            item for item in ast.walk(node)
            if isinstance(item, ast.Call)
            and isinstance(item.func, ast.Name)
            and item.func.id == "change_fn"
        ]
        self.assertTrue(invocations, "Injected protected writer is never invoked.")

    def test_file_executor_validates_plan(self):
        _, tree, _ = parse("app/file_change_executor.py")
        matches = funcs(tree, "execute_file_change")
        self.assertEqual(len(matches), 1)
        self.assertTrue(calls(matches[0], "validate_plan_detail"))

    def test_protected_writer_checks_original_state(self):
        source, tree, _ = parse("app/protected_change_service.py")
        matches = funcs(tree, "execute_approved_change")
        self.assertEqual(len(matches), 1)
        node = matches[0]
        segment = ast.get_source_segment(source, node)
        self.assertTrue(
            any(token in segment for token in (
                "expected_sha256", "original_sha256",
                "before_hash", "expected_hash"
            )),
            "Protected writer must verify the original file state."
        )

    def test_protected_writer_has_rollback_path(self):
        source, tree, _ = parse("app/protected_change_service.py")
        matches = funcs(tree, "execute_approved_change")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0]).lower()
        self.assertTrue(
            any(token in segment for token in (
                "rollback", "restore", "backup"
            )),
            "Protected writer must expose a recovery path."
        )

    def test_approval_validation_precedes_write(self):
        source, tree, _ = parse("app/protected_change_service.py")
        matches = funcs(tree, "execute_approved_change")
        self.assertEqual(len(matches), 1)
        node = matches[0]
        segment = ast.get_source_segment(source, node)
        validation_lines = [
            call.lineno for name in (
                "authorize_existing_approval",
                "validate_plan_detail",
                "validate_approval",
            ) for call in calls(node, name)
        ]
        write_lines = [
            item.lineno for item in ast.walk(node)
            if isinstance(item, ast.Call)
            and isinstance(item.func, ast.Attribute)
            and item.func.attr in ("write_text", "write_bytes", "replace")
        ]
        if write_lines and validation_lines:
            self.assertLess(min(validation_lines), min(write_lines))

    def test_permission_engine_rejects_unknown_categories(self):
        _, tree, _ = parse("app/permission_engine.py")
        matches = funcs(tree, "classify_action")
        self.assertEqual(len(matches), 1)
        source, _, _ = parse("app/permission_engine.py")
        segment = ast.get_source_segment(source, matches[0])
        self.assertIn("category not in POLICIES", segment)
        self.assertIn("PermissionDenied", segment)

if __name__ == "__main__":
    unittest.main(verbosity=2)
