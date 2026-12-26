from app.permission_engine import init_permission_db
import hashlib
import json
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from app.testing_executor import execute_testing, TestingExecutionError, TEST_MODULES

class TestingExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "app").mkdir()
        (self.root / "tests").mkdir()
        for module in TEST_MODULES:
            p = self.root / Path(*module.split(".")).with_suffix(".py")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# test fixture\n", encoding="utf-8")
        self.db = self.root / "test.sqlite3"
        init_permission_db(self.db)
        self.tid = "testing-task"
        self.plan = {
            "version": 1, "status": "planned", "category": "testing",
            "title": "Run tests", "request": "run approved tests",
            "steps": ["Run approved unittest modules"],
            "requires_user_approval": True,
            "execution": {"performed": False, "commands_executed": False,
                          "files_modified": False}
        }
        self.detail = json.dumps(self.plan)
        payload = {
            "task_id": self.tid,
            "plan_sha256": hashlib.sha256(self.detail.encode()).hexdigest(),
            "category": "testing", "scope": "approved_unittest_allowlist"
        }
        with closing(sqlite3.connect(self.db)) as con:
            con.executescript("""
                CREATE TABLE tasks(id TEXT PRIMARY KEY,created_at TEXT,status TEXT,title TEXT,detail TEXT,result TEXT);
                CREATE TABLE approvals(id TEXT PRIMARY KEY,created_at TEXT,status TEXT,action TEXT,payload TEXT,note TEXT);
            """)
            con.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?)",
                        (self.tid, "now", "ready_for_execution",
                         "Run tests", self.detail, ""))
            con.execute("INSERT INTO approvals VALUES(?,?,?,?,?,?)",
                        ("a1", "now", "approved_for_test_execution",
                         "testing_execution_authorization", json.dumps(payload), "ok"))
            con.commit()

    def tearDown(self):
        self.temp.cleanup()

    def read(self, sql):
        with closing(sqlite3.connect(self.db)) as con:
            return con.execute(sql).fetchone()

    def test_approved_suite_executes_and_persists(self):
        runner = Mock(return_value=SimpleNamespace(returncode=0, stdout="OK", stderr=""))
        result = execute_testing(self.db, self.tid, runner)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.read("SELECT status FROM tasks")[0], "completed")
        self.assertEqual(self.read("SELECT status FROM approvals")[0], "consumed")
        args, kwargs = runner.call_args
        self.assertEqual(tuple(args[0][3:]), TEST_MODULES)
        self.assertEqual(kwargs["timeout"], 180)
        self.assertNotIn("shell", kwargs)

    def test_nonzero_exit_is_failed(self):
        runner = Mock(return_value=SimpleNamespace(returncode=1, stdout="FAIL", stderr=""))
        result = execute_testing(self.db, self.tid, runner)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.read("SELECT status FROM tasks")[0], "failed")

    def test_timeout_is_recorded(self):
        runner = Mock(side_effect=subprocess.TimeoutExpired("unittest", 180))
        result = execute_testing(self.db, self.tid, runner)
        self.assertTrue(result["timed_out"])
        self.assertEqual(self.read("SELECT status FROM tasks")[0], "failed")

    def test_wrong_hash_rejected(self):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("UPDATE tasks SET detail=?", (self.detail + " ",))
            con.commit()
        with self.assertRaises(TestingExecutionError):
            execute_testing(self.db, self.tid, Mock())

    def test_unapproved_rejected(self):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("UPDATE approvals SET status='pending'")
            con.commit()
        with self.assertRaises(TestingExecutionError):
            execute_testing(self.db, self.tid, Mock())

    def test_duplicate_execution_rejected(self):
        runner = Mock(return_value=SimpleNamespace(returncode=0, stdout="OK", stderr=""))
        execute_testing(self.db, self.tid, runner)
        with self.assertRaises(TestingExecutionError):
            execute_testing(self.db, self.tid, runner)
        self.assertEqual(runner.call_count, 1)

    def test_missing_task_rejected(self):
        with self.assertRaises(TestingExecutionError):
            execute_testing(self.db, "missing", Mock())

if __name__ == "__main__":
    unittest.main()
