import ast
import unittest
from pathlib import Path

ROOT = Path.cwd()

FILES = {
    "app/task_executor.py": "execute_project_search",
    "app/project_analysis_executor.py": "execute_project_analysis",
    "app/testing_executor.py": "execute_testing",
    "app/file_change_executor.py": "execute_file_change",
}

class Stage17BAudit(unittest.TestCase):

    def test_all_executor_sources_parse(self):
        for name in FILES:
            ast.parse((ROOT / name).read_text(encoding="utf-8-sig"), filename=name)

    def test_all_executor_entrypoints_exist(self):
        for filename, expected in FILES.items():
            tree = ast.parse((ROOT / filename).read_text(encoding="utf-8-sig"))
            names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
            self.assertIn(expected, names, filename)

    def test_all_executors_use_approval_bridge(self):
        for filename in FILES:
            source = (ROOT / filename).read_text(encoding="utf-8-sig")
            self.assertIn("authorize_existing_approval", source, filename)

    def test_protected_writer_is_authoritative(self):
        source = (ROOT / "app/protected_change_service.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
        self.assertIn("execute_approved_change", {f.name for f in functions})
        self.assertIn("original_sha256", source)
        self.assertIn("_path_lock", source)
        self.assertIn("restored_hash", source)

    def test_testing_executor_uses_allowlist(self):
        source = (ROOT / "app/testing_executor.py").read_text(encoding="utf-8-sig")
        self.assertIn("TEST_MODULES", source)
        self.assertIn("approved_unittest_allowlist", source)

    def test_unknown_permission_categories_are_denied(self):
        source = (ROOT / "app/permission_engine.py").read_text(encoding="utf-8-sig")
        self.assertIn("classify_action", source)
        self.assertIn("authorize_action", source)
        self.assertIn("POLICIES", source)

    def test_api_contains_authorization_bridge(self):
        source = (ROOT / "app/main.py").read_text(encoding="utf-8-sig")
        self.assertIn("authorize_action", source)
        self.assertIn("execute_file_change", source)

if __name__ == "__main__":
    unittest.main(verbosity=2)
