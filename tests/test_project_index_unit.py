import unittest
from pathlib import Path
from app import project_index

class ProjectIndexUnitTests(unittest.TestCase):
    def test_ignored_backup_filename(self):
        self.assertTrue(project_index.ignored_filename("module.py.bak"))

    def test_normal_filename_not_ignored(self):
        self.assertFalse(project_index.ignored_filename("module.py"))

    def test_extract_symbols_accepts_python_path(self):
        result = project_index.extract_symbols(
            Path("sample.py"), "def sample_function():\n    return 1\n"
        )
        self.assertIsInstance(result, list)

    def test_make_chunks_returns_content(self):
        result = project_index.make_chunks("alpha\nbeta\n")
        self.assertTrue(result)

if __name__ == "__main__":
    unittest.main()