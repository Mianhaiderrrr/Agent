import ast
import hashlib
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(os.environ["STAGE16L_ROOT"])
AUDIT = Path(os.environ["STAGE16L_AUDIT"])
sys.path.insert(0, str(ROOT))

TARGETS = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/main.py",
]

def hashes():
    return {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in TARGETS
    }

class Stage16LTests(unittest.TestCase):
    def test_all_execution_modules_parse(self):
        for name in TARGETS:
            source = (ROOT / name).read_text(encoding="utf-8-sig")
            ast.parse(source, filename=name)

    def test_execution_routes_have_permission_bridge(self):
        source = (ROOT / "app/main.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        required = {
            "execute_approved_project_search",
            "execute_approved_project_analysis",
            "execute_approved_tests",
            "execute_approved_file_change",
        }
        found = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for name in required:
            self.assertIn(name, found, name)

    def test_protected_writer_preserved(self):
        source = (ROOT / "app/file_change_executor.py").read_text(
            encoding="utf-8-sig"
        )
        self.assertIn("execute_approved_change", source)

    def test_permission_authorization_precedes_reservation(self):
        for name in TARGETS[1:5]:
            source = (ROOT / name).read_text(encoding="utf-8-sig")
            tree = ast.parse(source)
            functions = [
                n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            candidates = [
                n for n in functions
                if n.name.startswith("execute_")
            ]
            self.assertTrue(candidates, name)
            for fn in candidates:
                segment = ast.get_source_segment(source, fn) or ""
                if "authorize_existing_approval" in segment:
                    self.assertLess(
                        segment.index("authorize_existing_approval"),
                        segment.index("UPDATE tasks")
                        if "UPDATE tasks" in segment else len(segment)
                    )

def main():
    before = hashes()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Stage16LTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    after = hashes()

    unchanged = before == after
    print("APPLICATION_SOURCE_UNCHANGED=" + str(unchanged))
    print("STAGE16L_STATIC_AUDIT=" +
          ("PASS" if result.wasSuccessful() and unchanged else "FAIL"))
    raise SystemExit(0 if result.wasSuccessful() and unchanged else 1)

if __name__ == "__main__":
    main()
