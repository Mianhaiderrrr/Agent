import ast
import hashlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(os.environ["AGENT_ROOT"])
AUDIT = Path(os.environ["STAGE16P_AUDIT"])

TARGETS = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/protected_change_service.py",
    "app/main.py",
]

def source(relative):
    return (ROOT / relative).read_text(encoding="utf-8-sig")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

before = {name: digest(ROOT / name) for name in TARGETS}

class Stage16PTests(unittest.TestCase):
    def test_permission_policy_matrix(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "stage16p_permission_engine", ROOT / "app/permission_engine.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        expected = {
            "read": (True, False),
            "local_write": (True, True),
            "protected_write": (True, True),
            "external": (False, True),
            "system": (False, True),
        }
        for category, pair in expected.items():
            policy = module.classify_action(category)
            self.assertEqual(
                (policy["allowed"], policy["approval_required"]),
                pair,
                category,
            )

    def test_approval_binding_and_replay_negative_cases(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "stage16p_permission_engine", ROOT / "app/permission_engine.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "permission.sqlite3"
            module.init_permission_db(db)

            approval = module.issue_approval(
                db, "read_project", "local_write",
                {"task_id": "p-test", "scope": "project"}
            )
            approval_id = approval["approval_id"]
            accepted = module.authorize_action(
                db, "read_project", "local_write",
                {"task_id": "p-test", "scope": "project"},
                approval_id=approval_id,
            )
            self.assertTrue(accepted)

            with self.assertRaises(Exception):
                module.authorize_action(
                    db, "read_project", "local_write",
                    {"task_id": "p-other", "scope": "project"},
                    approval_id=approval_id,
                )

            with self.assertRaises(Exception):
                module.authorize_action(
                    db, "read_project", "local_write",
                    {"task_id": "p-test", "scope": "project"},
                    approval_id=approval_id,
                )

    def test_all_execution_modules_have_permission_bridge(self):
        for relative in (
            "app/task_executor.py",
            "app/project_analysis_executor.py",
            "app/testing_executor.py",
            "app/file_change_executor.py",
        ):
            text = source(relative)
            self.assertIn("authorize_existing_approval", text, relative)

    def test_file_change_writer_is_injected_not_reimplemented(self):
        text = source("app/file_change_executor.py")
        tree = ast.parse(text)
        self.assertIn(
            "from app.protected_change_service import execute_approved_change",
            text,
        )
        self.assertIn("change_fn(staged", text)
        definitions = [
            node for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "execute_approved_change"
        ]
        self.assertEqual(definitions, [])

    def test_protected_writer_has_single_definition(self):
        tree = ast.parse(source("app/protected_change_service.py"))
        definitions = [
            node for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "execute_approved_change"
        ]
        self.assertEqual(len(definitions), 1)

    def test_task_governance_is_not_execution(self):
        text = source("app/main.py")
        start = text.index("def decide_task_governance_approval")
        end = text.index("\ndef ", start + 5)
        body = text[start:end]
        self.assertIn("approved_not_executed", body)
        self.assertIn("execution_performed", body)
        self.assertNotIn("execute_approved_change(", body)

    def test_sources_unchanged(self):
        changed = [
            name for name in TARGETS
            if digest(ROOT / name) != before[name]
        ]
        self.assertEqual(changed, [])

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Stage16PTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    changed = [
        name for name in TARGETS
        if digest(ROOT / name) != before[name]
    ]
    print("APPLICATION_SOURCE_MODIFIED=" + ("YES" if changed else "NO"))
    if changed:
        print("CHANGED_FILES=" + ",".join(changed))
    raise SystemExit(0 if result.wasSuccessful() and not changed else 1)
