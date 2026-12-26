from app.permission_engine import init_permission_db
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from app.task_executor import execute_project_search, TaskExecutionError

class ExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "case.sqlite3"
        init_permission_db(self.db)
        self.tid = "test-task"
        self.aid = "test-approval"
        self.plan = {
            "version": 1, "status": "planned", "category": "project_search",
            "title": "Find task planner", "request": "task planner",
            "steps": ["Search local project index"],
            "requires_user_approval": True,
            "execution": {"performed": False, "commands_executed": False,
                          "files_modified": False}
        }
        detail = json.dumps(self.plan)
        payload = {
            "task_id": self.tid,
            "plan_sha256": hashlib.sha256(detail.encode()).hexdigest(),
            "category": "project_search",
            "scope": "read_only_local_project_index"
        }
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("CREATE TABLE tasks(id TEXT PRIMARY KEY,created_at TEXT,status TEXT,title TEXT,detail TEXT,result TEXT)")
            con.execute("CREATE TABLE approvals(id TEXT PRIMARY KEY,created_at TEXT,status TEXT,action TEXT,payload TEXT,note TEXT)")
            con.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?)",
                        (self.tid, "now", "ready_for_execution",
                         self.plan["title"], detail, ""))
            con.execute("INSERT INTO approvals VALUES(?,?,?,?,?,?)",
                        (self.aid, "now", "approved_for_read_only_execution",
                         "project_search_execution_authorization",
                         json.dumps(payload), "approved"))
            con.commit()

    def tearDown(self):
        self.temp.cleanup()

    def read(self, sql, args=()):
        with closing(sqlite3.connect(self.db)) as con:
            row = con.execute(sql, args).fetchone()
            con.commit()
            return row

    def test_search_and_persist(self):
        calls = []
        result = execute_project_search(self.db, self.tid,
            lambda db, q: calls.append(q) or "app/task_planner.py:1")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(calls, ["task planner"])
        self.assertEqual(self.read("SELECT status FROM tasks")[0], "completed")
        self.assertEqual(self.read("SELECT status FROM approvals")[0], "consumed")

    def test_duplicate_blocked(self):
        execute_project_search(self.db, self.tid, lambda *_: "match")
        with self.assertRaises(TaskExecutionError) as cm:
            execute_project_search(self.db, self.tid, lambda *_: "again")
        self.assertEqual(cm.exception.status_code, 409)

    def test_failure_persisted(self):
        def fail(*args): raise RuntimeError("simulated failure")
        result = execute_project_search(self.db, self.tid, fail)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.read("SELECT status FROM tasks")[0], "failed")

    def test_unapproved_blocked(self):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("UPDATE approvals SET status='pending'")
            con.commit()
        with self.assertRaises(TaskExecutionError) as cm:
            execute_project_search(self.db, self.tid, lambda *_: "no")
        self.assertEqual(cm.exception.status_code, 403)

    def test_wrong_category_blocked(self):
        self.plan["category"] = "development"
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("UPDATE tasks SET detail=?", (json.dumps(self.plan),))
            con.commit()
        with self.assertRaises(TaskExecutionError):
            execute_project_search(self.db, self.tid, lambda *_: "no")

    def test_stale_hash_blocked(self):
        self.plan["request"] = "different query"
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("UPDATE tasks SET detail=?", (json.dumps(self.plan),))
            con.commit()
        with self.assertRaises(TaskExecutionError) as cm:
            execute_project_search(self.db, self.tid, lambda *_: "no")
        self.assertEqual(cm.exception.status_code, 409)

if __name__ == "__main__":
    unittest.main()
