import tempfile
import unittest
from pathlib import Path

from app.project_index import (
    init_index_db,
    start_indexing,
    get_index_status,
    search_index,
)

class ProjectIndexWorkflowTests(unittest.TestCase):
    def test_complete_index_workflow(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "project"
            root.mkdir()
            (root / "example.py").write_text(
                "def unique_agent_workflow():\n    return 'workflow_verified'\n",
                encoding="utf-8",
            )
            db = Path(folder) / "index.sqlite3"

            init_index_db(db)
            result = start_indexing(root, db)
            self.assertIn(result["status"], ("started", "already_running"))

            import app.project_index as index
            thread = index._index_thread
            if thread is not None:
                thread.join(timeout=30)
                self.assertFalse(thread.is_alive())

            status = get_index_status(db)
            self.assertIsNotNone(status["run"])
            self.assertIn(
                status["run"]["status"],
                ("completed", "completed_with_warnings"),
            )
            self.assertGreater(status["counts"]["files"], 0)

            results = search_index(db, "unique_agent_workflow")
            self.assertIn("unique_agent_workflow", results)

if __name__ == "__main__":
    unittest.main()
