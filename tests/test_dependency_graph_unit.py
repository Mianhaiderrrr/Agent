import unittest
import tempfile
import sqlite3
from pathlib import Path
from app import dependency_graph

class DependencyGraphUnitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "agent" / "index.db"
        self.db.parent.mkdir()
        con = sqlite3.connect(str(self.db))
        try:
            con.execute("CREATE TABLE project_files(path TEXT PRIMARY KEY)")
            con.execute("""CREATE TABLE project_imports(
                path TEXT, imported_module TEXT, line INTEGER
            )""")
            con.commit()
        finally:
            con.close()

    def tearDown(self):
        self.temp.cleanup()

    def test_graph_report_handles_empty_database(self):
        result = dependency_graph.graph_report(self.db)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["node_count"], 0)
        self.assertEqual(result["edge_count"], 0)

    def test_cycle_report_handles_empty_database(self):
        result = dependency_graph.cycle_report(self.db)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["cycle_count"], 0)
        self.assertEqual(result["cycles"], [])

if __name__ == "__main__":
    unittest.main()