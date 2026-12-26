import unittest
import tempfile
import sqlite3
from pathlib import Path
from app import dependency_intelligence

class DependencyIntelligenceUnitTests(unittest.TestCase):
    def test_active_accepts_normal_path(self):
        self.assertTrue(dependency_intelligence._active("app/example.py"))

    def test_active_rejects_frontend_review(self):
        self.assertFalse(dependency_intelligence._active("frontend_review/example.py"))

    def test_normalise_returns_stable_value(self):
        self.assertEqual(
            dependency_intelligence._normalise("app/./nested/../example.py"),
            "app/example.py"
        )

    def test_normalise_rejects_root_traversal(self):
        self.assertEqual(dependency_intelligence._normalise("../outside.py"), "")

    def test_load_handles_empty_database(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "agent" / "index.db"
            db.parent.mkdir()
            con = sqlite3.connect(str(db))
            try:
                con.execute("CREATE TABLE project_files(path TEXT PRIMARY KEY)")
                con.execute("""CREATE TABLE project_imports(
                    path TEXT, imported_module TEXT, line INTEGER
                )""")
                con.commit()
            finally:
                con.close()

            result = dependency_intelligence._load(db)
            self.assertEqual(result[:6], (set(), [], [], {}, 0, 0))

if __name__ == "__main__":
    unittest.main()