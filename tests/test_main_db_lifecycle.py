import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import app.main as main


class MainDatabaseLifecycleTests(unittest.TestCase):
    def test_commit_and_close(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "test.sqlite3"
            with patch.object(main, "DB_PATH", db_path):
                with main.db() as con:
                    con.execute("CREATE TABLE sample (value TEXT)")
                    con.execute("INSERT INTO sample VALUES (?)", ("saved",))

                with self.assertRaises(sqlite3.ProgrammingError):
                    con.execute("SELECT 1")

                with closing(sqlite3.connect(db_path)) as check:
                    self.assertEqual(
                        check.execute("SELECT value FROM sample").fetchone()[0],
                        "saved",
                    )

    def test_rollback_and_close(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "test.sqlite3"
            with patch.object(main, "DB_PATH", db_path):
                with main.db() as con:
                    con.execute("CREATE TABLE sample (value TEXT)")

                with self.assertRaisesRegex(RuntimeError, "rollback test"):
                    with main.db() as con:
                        con.execute("INSERT INTO sample VALUES (?)", ("discard",))
                        raise RuntimeError("rollback test")

                with self.assertRaises(sqlite3.ProgrammingError):
                    con.execute("SELECT 1")

                with closing(sqlite3.connect(db_path)) as check:
                    self.assertEqual(
                        check.execute("SELECT COUNT(*) FROM sample").fetchone()[0],
                        0,
                    )


if __name__ == "__main__":
    unittest.main()
