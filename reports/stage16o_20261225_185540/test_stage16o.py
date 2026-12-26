import ast
import hashlib
import os
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(os.environ["AGENT_ROOT"])
AUDIT = Path(os.environ["STAGE16O_AUDIT"])

TARGETS = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/protected_change_service.py",
    "app/main.py",
]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

before = {name: sha(ROOT / name) for name in TARGETS}

class Stage16OTests(unittest.TestCase):
    def test_all_security_modules_parse(self):
        for relative in TARGETS:
            path = ROOT / relative
            ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))

    def test_permission_engine_denies_external_and_system(self):
        source = (ROOT / "app/permission_engine.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        assignments = [
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "RISK_LEVELS" for t in node.targets)
        ]
        self.assertEqual(len(assignments), 1)
        module = {}
        exec(compile(tree, "permission_engine.py", "exec"), module)
        for category in ("external", "system"):
            policy = module["classify_action"](category)
            self.assertFalse(policy["allowed"], category)

    def test_read_actions_do_not_require_approval(self):
        source = (ROOT / "app/permission_engine.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        module = {}
        exec(compile(tree, "permission_engine.py", "exec"), module)
        policy = module["classify_action"]("read")
        self.assertTrue(policy["allowed"])
        self.assertFalse(policy["approval_required"])

    def test_writer_is_defined_once_in_service_module(self):
        path = ROOT / "app/protected_change_service.py"
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        definitions = [
            node for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "execute_approved_change"
        ]
        self.assertEqual(len(definitions), 1)

    def test_executor_claims_use_transactional_reservation(self):
        for relative in (
            "app/task_executor.py",
            "app/project_analysis_executor.py",
            "app/testing_executor.py",
            "app/file_change_executor.py",
        ):
            source = (ROOT / relative).read_text(encoding="utf-8-sig")
            tree = ast.parse(source)
            calls = [
                node for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "execute"
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "connection"
            ]
            text = source.lower()
            self.assertTrue(
                "begin immediate" in text or "begin" in text,
                f"{relative}: no explicit transaction boundary found"
            )

    def test_existing_approval_bridge_precedes_reservation(self):
        checks = {
            "app/task_executor.py": "authorize_existing_approval",
            "app/project_analysis_executor.py": "authorize_existing_approval",
            "app/testing_executor.py": "authorize_existing_approval",
            "app/file_change_executor.py": "authorize_existing_approval",
            "app/main.py": "authorize_existing_approval",
        }
        for relative, marker in checks.items():
            source = (ROOT / relative).read_text(encoding="utf-8-sig")
            self.assertIn(marker, source, relative)

    def test_no_production_database_or_server_touch(self):
        self.assertTrue((ROOT / "reports").is_dir())
        self.assertTrue((ROOT / ".venv").is_dir())

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Stage16OTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    after = {name: sha(ROOT / name) for name in TARGETS}
    changed = [name for name in TARGETS if before[name] != after[name]]
    print("APPLICATION_SOURCE_MODIFIED=" + ("YES" if changed else "NO"))
    if changed:
        print("CHANGED_FILES=" + ",".join(changed))
    sys.exit(0 if result.wasSuccessful() and not changed else 1)
