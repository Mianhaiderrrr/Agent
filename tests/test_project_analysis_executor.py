from app.permission_engine import init_permission_db
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app.project_analysis_executor import (
    execute_project_analysis, ProjectAnalysisError
)


class ProjectAnalysisExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "test.sqlite3"
        init_permission_db(self.db)
        with closing(sqlite3.connect(self.db)) as con:
            con.executescript("""
                CREATE TABLE tasks(
                    id TEXT PRIMARY KEY, created_at TEXT, status TEXT,
                    title TEXT, detail TEXT, result TEXT
                );
                CREATE TABLE approvals(
                    id TEXT PRIMARY KEY, created_at TEXT, status TEXT,
                    action TEXT, payload TEXT, note TEXT
                );
            """)
            con.commit()

        self.task_id = "analysis-test"
        self.plan = {
            "version": 1,
            "status": "planned",
            "title": "Analyze project architecture",
            "request": "analyze project architecture",
            "category": "project_analysis",
            "steps": ["Inspect project intelligence"],
            "requires_user_approval": True,
            "execution": {
                "performed": False,
                "commands_executed": False,
                "files_modified": False
            }
        }
        self.detail = json.dumps(self.plan)
        plan_hash = hashlib.sha256(self.detail.encode()).hexdigest()
        payload = {
            "task_id": self.task_id,
            "plan_sha256": plan_hash,
            "category": "project_analysis"
        }
        with closing(sqlite3.connect(self.db)) as con:
            con.execute(
                "INSERT INTO tasks VALUES(?,?,?,?,?,?)",
                (self.task_id, "now", "ready_for_execution",
                 self.plan["title"], self.detail, "")
            )
            con.execute(
                "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
                ("approval-1", "now", "approved_for_read_only_execution",
                 "project_analysis_execution_authorization",
                 json.dumps(payload), "approved")
            )
            con.commit()

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def report(_):
        return {"status": "ready", "summary": {"indexed_files": 10}}

    def test_analysis_and_persistence(self):
        result = execute_project_analysis(self.db, self.task_id, self.report)
        self.assertEqual(result["status"], "completed")
        self.assertFalse(result["execution"]["files_modified"])
        with closing(sqlite3.connect(self.db)) as con:
            task = con.execute(
                "SELECT status,result FROM tasks WHERE id=?", (self.task_id,)
            ).fetchone()
            approval = con.execute(
                "SELECT status FROM approvals WHERE id='approval-1'"
            ).fetchone()
        self.assertEqual(task[0], "completed")
        self.assertIn("indexed_files", task[1])
        self.assertEqual(approval[0], "consumed")

    def test_duplicate_execution_blocked(self):
        execute_project_analysis(self.db, self.task_id, self.report)
        with self.assertRaises(ProjectAnalysisError) as ctx:
            execute_project_analysis(self.db, self.task_id, self.report)
        self.assertEqual(ctx.exception.status_code, 409)

    def test_missing_task(self):
        with self.assertRaises(ProjectAnalysisError) as ctx:
            execute_project_analysis(self.db, "missing", self.report)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_unapproved_task_blocked(self):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute(
                "UPDATE approvals SET status='pending' WHERE id='approval-1'"
            )
            con.commit()
        with self.assertRaises(ProjectAnalysisError) as ctx:
            execute_project_analysis(self.db, self.task_id, self.report)
        self.assertEqual(ctx.exception.status_code, 403)

    def test_wrong_category_blocked(self):
        self.plan["category"] = "testing"
        changed = json.dumps(self.plan)
        plan_hash = hashlib.sha256(changed.encode()).hexdigest()
        payload = json.dumps({
            "task_id": self.task_id,
            "plan_sha256": plan_hash,
            "category": "testing"
        })
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("UPDATE tasks SET detail=? WHERE id=?",
                        (changed, self.task_id))
            con.execute("UPDATE approvals SET payload=? WHERE id='approval-1'",
                        (payload,))
            con.commit()
        with self.assertRaises(ProjectAnalysisError) as ctx:
            execute_project_analysis(self.db, self.task_id, self.report)
        self.assertEqual(ctx.exception.status_code, 403)

    def test_report_failure_persisted(self):
        def fail(_):
            raise RuntimeError("test failure")
        result = execute_project_analysis(self.db, self.task_id, fail)
        self.assertEqual(result["status"], "failed")
        with closing(sqlite3.connect(self.db)) as con:
            status = con.execute(
                "SELECT status FROM tasks WHERE id=?", (self.task_id,)
            ).fetchone()[0]
        self.assertEqual(status, "failed")


if __name__ == "__main__":
    unittest.main()
