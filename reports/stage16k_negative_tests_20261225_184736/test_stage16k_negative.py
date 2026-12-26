import ast
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(os.environ["STAGE16K_ROOT"])
AUDIT = Path(os.environ["STAGE16K_AUDIT"])
sys.path.insert(0, str(ROOT))

from app.permission_engine import (
    init_permission_db,
    issue_approval,
    authorize_action,
    authorize_existing_approval,
    audit_history,
    PermissionDenied,
    ApprovalRequired,
)

class Stage16KTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "isolated.sqlite3"
        init_permission_db(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_missing_approval_rejected(self):
        with self.assertRaises(ApprovalRequired):
            authorize_action(
                self.db, "write_project", "local_write", {"target": "x"}
            )

    def test_mismatched_details_rejected(self):
        details = {"target": "alpha"}
        approval = issue_approval(
            self.db, "write_project", "local_write", details
        )
        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "write_project", "local_write",
                {"target": "beta"}, approval["approval_id"]
            )

    def test_wrong_action_rejected(self):
        details = {"target": "alpha"}
        approval = issue_approval(
            self.db, "write_project", "local_write", details
        )
        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "delete_project", "local_write",
                details, approval["approval_id"]
            )

    def test_expired_approval_rejected(self):
        details = {"target": "alpha"}
        approval = issue_approval(
            self.db, "write_project", "local_write", details, ttl=1
        )
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        con.execute(
            "UPDATE permission_approvals SET expires_at=? WHERE id=?",
            (time.time() - 10, approval["approval_id"])
        )
        con.commit()
        con.close()

        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "write_project", "local_write",
                details, approval["approval_id"]
            )

    def test_replay_rejected(self):
        details = {"target": "alpha"}
        approval = issue_approval(
            self.db, "write_project", "local_write", details
        )
        aid = approval["approval_id"]

        first = authorize_action(
            self.db, "write_project", "local_write", details, aid
        )
        self.assertTrue(first.get("allowed", True))

        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "write_project", "local_write", details, aid
            )

    def test_concurrent_single_use_exactly_one_winner(self):
        details = {"target": "concurrent"}
        approval = issue_approval(
            self.db, "write_project", "local_write", details
        )
        aid = approval["approval_id"]
        barrier = threading.Barrier(2)

        def attempt():
            barrier.wait()
            try:
                authorize_action(
                    self.db, "write_project", "local_write", details, aid
                )
                return "accepted"
            except (PermissionDenied, ApprovalRequired):
                return "rejected"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: attempt(), range(2)))

        self.assertEqual(results.count("accepted"), 1, results)
        self.assertEqual(results.count("rejected"), 1, results)

    def test_external_category_never_authorized(self):
        details = {"target": "outside"}
        with self.assertRaises(PermissionDenied):
            issue_approval(
                self.db, "external_action", "external", details
            )

    def test_permission_audit_records_replay_denial(self):
        details = {"target": "audit"}
        approval = issue_approval(
            self.db, "write_project", "local_write", details
        )
        aid = approval["approval_id"]

        authorize_action(
            self.db, "write_project", "local_write", details, aid
        )
        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "write_project", "local_write", details, aid
            )

        history = audit_history(self.db)
        self.assertGreaterEqual(len(history), 2)

    def test_existing_approval_missing_reference_rejected(self):
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        con.execute("""
            CREATE TABLE approvals (
                id TEXT PRIMARY KEY,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                payload TEXT NOT NULL
            )
        """)
        con.commit()
        con.execute("BEGIN IMMEDIATE")

        try:
            with self.assertRaises(ApprovalRequired):
                authorize_existing_approval(
                    con, "read_project", "read", {},
                    None, "project_search_execution_authorization",
                    "approved_for_read_only_execution", {}
                )
        finally:
            con.rollback()
            con.close()

    def test_existing_approval_payload_mismatch_rejected(self):
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        con.execute("""
            CREATE TABLE approvals (
                id TEXT PRIMARY KEY,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                payload TEXT NOT NULL
            )
        """)
        aid = str(uuid.uuid4())
        con.execute(
            "INSERT INTO approvals VALUES (?, ?, ?, ?)",
            (aid, "project_search_execution_authorization",
             "approved_for_read_only_execution",
             json.dumps({"task_id": "actual"}))
        )
        con.commit()
        con.execute("BEGIN IMMEDIATE")

        try:
            with self.assertRaises(PermissionDenied):
                authorize_existing_approval(
                    con, "read_project", "read", {"task_id": "wrong"},
                    aid, "project_search_execution_authorization",
                    "approved_for_read_only_execution",
                    {"task_id": "wrong"}
                )
        finally:
            con.rollback()
            con.close()

def main():
    targets = [
        "app/permission_engine.py",
        "app/task_executor.py",
        "app/project_analysis_executor.py",
        "app/testing_executor.py",
        "app/file_change_executor.py",
        "app/main.py",
    ]
    before = {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in targets
    }

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Stage16KTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)

    after = {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in targets
    }

    unchanged = before == after
    print("\nAPPLICATION_SOURCE_UNCHANGED=" + str(unchanged))
    print("STAGE16K_NEGATIVE_TESTS=" + ("PASS" if result.wasSuccessful() and unchanged else "FAIL"))

    if not unchanged:
        print("ERROR: Application source hash changed during isolated tests.")

    raise SystemExit(0 if result.wasSuccessful() and unchanged else 1)

if __name__ == "__main__":
    main()
