from app.permission_engine import init_permission_db
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app.file_change_executor import (
    execute_file_change, FileChangeExecutionError, ACTION, APPROVED
)
from app.critical_protection import ProtectionManager
from app.protected_change_service import inspect_target


class FileChangeExecutorTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.target = self.root / "sample.py"
        self.target.write_text("VALUE = 1\n", encoding="utf-8")

        self.manager = ProtectionManager(root=self.root)
        self.db = self.root / "test.sqlite3"
        init_permission_db(self.db)

        self.task_id = "file-task"
        self.protected_id = "protected-1"
        self.task_approval_id = "task-approval-1"

        self.detail = json.dumps({
            "version": 1,
            "status": "planned",
            "category": "file_change",
            "title": "Update sample",
            "request": "Update sample Python file",
            "requires_user_approval": True,
            "requires_protected_change_approval": True,
            "steps": ["Review change", "Apply approved change"],
            "execution": {
                "performed": False,
                "commands_executed": False,
                "files_modified": False,
            },
        })

        info = inspect_target("sample.py", self.manager)

        self.staged = {
            "path": "sample.py",
            "content": "VALUE = 2\n",
            "original_sha256": info["sha256"],
        }

        self.staged_json = json.dumps(self.staged)

        task_payload = {
            "task_id": self.task_id,
            "plan_sha256": hashlib.sha256(
                self.detail.encode()
            ).hexdigest(),
            "protected_change_approval_id": self.protected_id,
            "staged_payload_sha256": hashlib.sha256(
                self.staged_json.encode()
            ).hexdigest(),
        }

        with closing(sqlite3.connect(self.db)) as con:
            con.executescript("""
                CREATE TABLE tasks(
                    id TEXT PRIMARY KEY,
                    created_at TEXT,
                    status TEXT,
                    title TEXT,
                    detail TEXT,
                    result TEXT
                );
                CREATE TABLE approvals(
                    id TEXT PRIMARY KEY,
                    created_at TEXT,
                    status TEXT,
                    action TEXT,
                    payload TEXT,
                    note TEXT
                );
            """)

            con.execute(
                "INSERT INTO tasks VALUES(?,?,?,?,?,?)",
                (
                    self.task_id, "now", "ready_for_execution",
                    "Update sample", self.detail, "",
                ),
            )

            con.execute(
                "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
                (
                    self.protected_id, "now", "pending",
                    "protected_file_change", self.staged_json, "Pending",
                ),
            )

            con.execute(
                "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
                (
                    self.task_approval_id, "now", APPROVED,
                    ACTION, json.dumps(task_payload), "Approved",
                ),
            )

            con.commit()

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, sql):
        with closing(sqlite3.connect(self.db)) as con:
            return con.execute(sql).fetchone()

    def test_approved_change_applies_and_persists(self):
        result = execute_file_change(
            self.db, self.task_id,
            protection_manager=self.manager,
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(
            self.target.read_text(encoding="utf-8"),
            "VALUE = 2\n",
        )
        self.assertEqual(
            self.read("SELECT status FROM tasks")[0],
            "completed",
        )
        self.assertEqual(
            self.read(
                "SELECT status FROM approvals WHERE id='protected-1'"
            )[0],
            "executed",
        )

    def test_duplicate_execution_rejected(self):
        execute_file_change(
            self.db, self.task_id,
            protection_manager=self.manager,
        )

        with self.assertRaises(FileChangeExecutionError):
            execute_file_change(
                self.db, self.task_id,
                protection_manager=self.manager,
            )

    def test_stale_file_hash_does_not_overwrite(self):
        self.target.write_text("VALUE = 99\n", encoding="utf-8")

        with self.assertRaises(FileChangeExecutionError):
            execute_file_change(
                self.db, self.task_id,
                protection_manager=self.manager,
            )

        self.assertEqual(
            self.target.read_text(encoding="utf-8"),
            "VALUE = 99\n",
        )

    def test_missing_execution_approval_rejected(self):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute(
                "UPDATE approvals SET status='pending' WHERE id=?",
                (self.task_approval_id,),
            )
            con.commit()

        with self.assertRaises(FileChangeExecutionError):
            execute_file_change(
                self.db, self.task_id,
                protection_manager=self.manager,
            )

    def test_changed_plan_hash_rejected(self):
        with closing(sqlite3.connect(self.db)) as con:
            row = json.loads(
                con.execute(
                    "SELECT payload FROM approvals WHERE id=?",
                    (self.task_approval_id,),
                ).fetchone()[0]
            )
            row["plan_sha256"] = "0" * 64
            con.execute(
                "UPDATE approvals SET payload=? WHERE id=?",
                (json.dumps(row), self.task_approval_id),
            )
            con.commit()

        with self.assertRaises(FileChangeExecutionError):
            execute_file_change(
                self.db, self.task_id,
                protection_manager=self.manager,
            )

    def test_failed_write_is_persisted(self):
        def fail(payload, **kwargs):
            raise RuntimeError("Injected failure")

        with self.assertRaises(FileChangeExecutionError):
            execute_file_change(
                self.db, self.task_id,
                protection_manager=self.manager,
                change_fn=fail,
            )

        self.assertEqual(
            self.read("SELECT status FROM tasks")[0],
            "failed",
        )
        self.assertEqual(
            self.read(
                "SELECT status FROM approvals WHERE id='protected-1'"
            )[0],
            "failed",
        )
        self.assertEqual(
            self.target.read_text(encoding="utf-8"),
            "VALUE = 1\n",
        )


if __name__ == "__main__":
    unittest.main()
