import json
import sqlite3
import tempfile
import hashlib
import unittest
from pathlib import Path

from app.agent_approval_bridge import (
    AgentApprovalBridge,
    AgentApprovalBridgeError,
)

class ApprovalBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "legacy.sqlite3")
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        con.executescript("""
        CREATE TABLE approvals (
            id TEXT PRIMARY KEY,
            action TEXT,
            status TEXT,
            payload TEXT
        );
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            status TEXT,
            detail TEXT,
            category TEXT
        );
        """)
        self.detail = json.dumps({
            "version": 1,
            "status": "planned",
            "category": "project_search",
            "title": "Read-only project search",
            "request": "Search the local project",
            "steps": ["Search indexed project content"],
            "requires_user_approval": True,
            "execution": {
                "performed": False,
                "commands_executed": False,
                "files_modified": False
            }
        }, separators=(",", ":"))
        self.task_id = "legacy-1"
        self.approval_id = "approval-1"
        self.category = "project_search"
        digest = hashlib.sha256(self.detail.encode()).hexdigest()

        con.execute(
            "INSERT INTO tasks VALUES (?, ?, ?, ?)",
            (self.task_id, "ready_for_execution", self.detail, self.category)
        )
        con.execute(
            "INSERT INTO approvals VALUES (?, ?, ?, ?)",
            (
                self.approval_id,
                "project_search_execution_authorization",
                "approved_for_read_only_execution",
                json.dumps({"task_id": self.task_id, "plan_sha256": digest})
            )
        )
        con.commit()
        con.close()

        self.bridge = AgentApprovalBridge(
            lambda: sqlite3.connect(self.db)
        )

    def tearDown(self):
        self.tmp.cleanup()

    def validate(self, **overrides):
        args = dict(
            agent_id="agent-a",
            approver_id="human-b",
            approval_id=self.approval_id,
            category=self.category,
            legacy_task_id=self.task_id,
        )
        args.update(overrides)
        return self.bridge.validate(**args)

    def test_valid_approval(self):
        self.assertTrue(self.validate())

    def test_rejects_self_approval(self):
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate(approver_id="agent-a")

    def test_rejects_wrong_approval_id(self):
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate(approval_id="missing")

    def test_rejects_wrong_task_reference(self):
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate(legacy_task_id="other-task")

    def test_rejects_wrong_category(self):
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate(category="testing")

    def test_rejects_plan_category_mismatch(self):
        con = sqlite3.connect(self.db)
        altered = self.detail.replace(
            '"category":"project_search"',
            '"category":"project_analysis"'
        )
        digest = hashlib.sha256(altered.encode("utf-8")).hexdigest()
        con.execute(
            "UPDATE tasks SET detail=? WHERE id=?",
            (altered, self.task_id)
        )
        con.execute(
            "UPDATE approvals SET payload=? WHERE id=?",
            (json.dumps({
                "task_id": self.task_id,
                "plan_sha256": digest
            }), self.approval_id)
        )
        con.commit()
        con.close()

        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_wrong_approval_status(self):
        con = sqlite3.connect(self.db)
        con.execute(
            "UPDATE approvals SET status='pending' WHERE id=?",
            (self.approval_id,)
        )
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_plan_hash_mismatch(self):
        con = sqlite3.connect(self.db)
        con.execute(
            "UPDATE approvals SET payload=? WHERE id=?",
            (json.dumps({"task_id": self.task_id, "plan_sha256": "wrong"}),
             self.approval_id)
        )
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_unapproved_task(self):
        con = sqlite3.connect(self.db)
        con.execute(
            "UPDATE tasks SET status='queued' WHERE id=?",
            (self.task_id,)
        )
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_unknown_category(self):
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate(category="shell")

if __name__ == "__main__":
    unittest.main()