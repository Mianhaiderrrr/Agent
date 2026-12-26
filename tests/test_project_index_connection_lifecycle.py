from pathlib import Path
import os
import tempfile
import unittest

from app.project_index import connect, init_index_db


class ProjectIndexConnectionLifecycleTests(unittest.TestCase):
    def test_connection_commits_and_closes(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "index.sqlite3"
            with connect(db) as con:
                con.execute("CREATE TABLE sample(value TEXT)")
                con.execute("INSERT INTO sample VALUES('saved')")

            moved = db.with_suffix(".moved")
            db.replace(moved)
            with connect(moved) as con:
                self.assertEqual(
                    con.execute("SELECT value FROM sample").fetchone()[0],
                    "saved",
                )

    def test_exception_rolls_back_and_closes(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "index.sqlite3"
            with connect(db) as con:
                con.execute("CREATE TABLE sample(value TEXT)")

            with self.assertRaisesRegex(RuntimeError, "rollback"):
                with connect(db) as con:
                    con.execute("INSERT INTO sample VALUES('not saved')")
                    raise RuntimeError("rollback")

            moved = db.with_suffix(".moved")
            db.replace(moved)
            with connect(moved) as con:
                count = con.execute(
                    "SELECT COUNT(*) FROM sample"
                ).fetchone()[0]
                self.assertEqual(count, 0)

    def test_init_index_db_releases_database_file(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "index.sqlite3"
            init_index_db(db)
            moved = db.with_suffix(".moved")
            db.replace(moved)
            self.assertTrue(moved.exists())


if __name__ == "__main__":
    unittest.main()