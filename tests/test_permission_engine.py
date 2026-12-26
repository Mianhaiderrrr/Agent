import tempfile
import threading
import time
import unittest
from pathlib import Path

from app.permission_engine import (
    ApprovalRequired,
    PermissionDenied,
    audit_history,
    authorize_action,
    classify_action,
    init_permission_db,
    issue_approval,
)

class PermissionEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "permission.sqlite3"
        init_permission_db(self.db)
        self.details = {"target": "sample.txt", "operation": "modify"}

    def tearDown(self):
        self.temp.cleanup()

    def test_read_allowed_without_approval(self):
        self.assertTrue(
            authorize_action(self.db, "inspect", "read", self.details)["authorized"]
        )

    def test_write_requires_approval(self):
        with self.assertRaises(ApprovalRequired):
            authorize_action(self.db, "modify", "local_write", self.details)

    def test_exact_details_binding(self):
        approval = issue_approval(
            self.db, "modify", "local_write", self.details
        )
        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "modify", "local_write",
                {"target": "other.txt"}, approval["approval_id"]
            )

    def test_approval_is_single_use(self):
        approval = issue_approval(
            self.db, "modify", "local_write", self.details
        )
        authorize_action(
            self.db, "modify", "local_write",
            self.details, approval["approval_id"]
        )
        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "modify", "local_write",
                self.details, approval["approval_id"]
            )

    def test_expired_approval_rejected(self):
        approval = issue_approval(
            self.db, "modify", "local_write", self.details, ttl=1
        )
        time.sleep(1.1)
        with self.assertRaises(PermissionDenied):
            authorize_action(
                self.db, "modify", "local_write",
                self.details, approval["approval_id"]
            )

    def test_external_and_system_denied(self):
        for category in ("external", "system"):
            with self.assertRaises(PermissionDenied):
                authorize_action(self.db, "execute", category, self.details)

    def test_unknown_category_denied(self):
        with self.assertRaises(PermissionDenied):
            classify_action("unknown")

    def test_concurrent_approval_consumed_once(self):
        approval = issue_approval(
            self.db, "modify", "local_write", self.details
        )
        barrier = threading.Barrier(8)
        results = []
        lock = threading.Lock()

        def worker():
            barrier.wait()
            try:
                authorize_action(
                    self.db, "modify", "local_write",
                    self.details, approval["approval_id"]
                )
                value = "approved"
            except PermissionDenied:
                value = "denied"
            with lock:
                results.append(value)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(results.count("approved"), 1)
        self.assertEqual(results.count("denied"), 7)

    def test_audit_records_decisions(self):
        authorize_action(self.db, "inspect", "read", self.details)
        with self.assertRaises(ApprovalRequired):
            authorize_action(self.db, "modify", "local_write", self.details)
        history = audit_history(self.db)
        self.assertTrue(any(x["decision"] == "approved" for x in history))
        self.assertTrue(any(x["decision"] == "approval_required" for x in history))

    def test_audit_limit_is_bounded(self):
        for index in range(4):
            authorize_action(
                self.db, f"inspect-{index}", "read", self.details
            )
        self.assertEqual(len(audit_history(self.db, 2)), 2)

if __name__ == "__main__":
    unittest.main()