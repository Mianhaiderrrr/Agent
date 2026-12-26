import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.agent_approval_bridge import AgentApprovalBridge
from app.agent_orchestrator import AgentOrchestrator
from app.agent_task_store import AgentTaskStore
from app.critical_protection import ProtectionManager
from app.file_change_executor import (
    ACTION,
    APPROVED,
    execute_file_change,
)
from app.legacy_executor_adapter import LegacyExecutorAdapter
from app.permission_engine import init_permission_db
from app.protected_change_service import (
    inspect_target,
    execute_approved_change,
)
import app.executor_registry as registry


class AgentFileChangeEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.target = self.root / "sample.py"
        self.target.write_text("VALUE = 1\n", encoding="utf-8")

        self.db = self.root / "legacy.sqlite3"
        self.agent_db = self.root / "agent.sqlite3"
        self.task_id = "legacy-file-task"
        self.approval_id = "legacy-file-approval"
        self.protected_id = "protected-file-approval"
        self.manager = ProtectionManager(root=self.root)

        init_permission_db(self.db)

        detail = json.dumps({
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
        }, separators=(",", ":"))

        staged = {
            "path": "sample.py",
            "content": "VALUE = 2\n",
            "original_sha256": inspect_target(
                "sample.py", self.manager
            )["sha256"],
        }
        staged_json = json.dumps(staged)
        plan_hash = hashlib.sha256(detail.encode()).hexdigest()
        staged_hash = hashlib.sha256(staged_json.encode()).hexdigest()

        task_approval_payload = {
            "task_id": self.task_id,
            "category": "file_change",
            "plan_sha256": plan_hash,
            "protected_change_approval_id": self.protected_id,
            "staged_payload_sha256": staged_hash,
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
                    "Update sample", detail, "",
                ),
            )
            con.execute(
                "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
                (
                    self.protected_id, "now", "pending",
                    "protected_file_change", staged_json, "Pending",
                ),
            )
            con.execute(
                "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
                (
                    self.approval_id, "now", APPROVED,
                    ACTION, json.dumps(task_approval_payload), "Approved",
                ),
            )
            con.commit()

        self.store = AgentTaskStore(self.agent_db)
        self.bridge = AgentApprovalBridge(
            lambda: sqlite3.connect(str(self.db))
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_real_approval_to_protected_file_execution_chain(self):
        orchestrator = AgentOrchestrator(
            store=self.store,
            executor=LegacyExecutorAdapter(self.db),
            approval_validator=self.bridge.validate_agent_task_approval,
            approval_rejector=self.bridge.validate_agent_task_rejection,
        )

        default_manager = execute_approved_change.__defaults__[0]
        resolved_root = self.root.resolve(strict=True)

        with (
            patch.object(default_manager, "root", resolved_root),
            patch.object(
                default_manager,
                "backup_root",
                resolved_root / "test_backups",
            ),
            patch.object(
                default_manager,
                "audit_path",
                resolved_root / "test_audit.jsonl",
            ),
        ):
            resolved_target, _ = default_manager._resolve("sample.py")
            self.assertEqual(resolved_target, self.target.resolve(strict=True))
            task = orchestrator.submit_task(
                "agent-a",
                "file_change",
                {"legacy_task_id": self.task_id},
                approval_id=self.approval_id,
            )

            approved = orchestrator.approve_task(
                task["task_id"],
                "human-reviewer",
                self.approval_id,
            )
            self.assertEqual(approved["status"], "queued")
            self.assertEqual(
                self.target.read_text(encoding="utf-8"),
                "VALUE = 1\n",
            )

            result = orchestrator.run_task(task["task_id"])

        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(
            self.target.read_text(encoding="utf-8"),
            "VALUE = 2\n",
        )

        with closing(sqlite3.connect(self.db)) as con:
            legacy = con.execute(
                "SELECT status FROM tasks WHERE id=?",
                (self.task_id,),
            ).fetchone()
            task_approval = con.execute(
                "SELECT status FROM approvals WHERE id=?",
                (self.approval_id,),
            ).fetchone()
            protected_approval = con.execute(
                "SELECT status FROM approvals WHERE id=?",
                (self.protected_id,),
            ).fetchone()

        self.assertEqual(legacy[0], "completed")
        self.assertEqual(task_approval[0], "consumed")
        self.assertEqual(protected_approval[0], "executed")


if __name__ == "__main__":
    unittest.main()
