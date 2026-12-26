import json
import sqlite3
from contextlib import contextmanager
import tempfile
import unittest
from pathlib import Path

from app.permission_engine import (
    init_permission_db,
    authorize_existing_approval,
    PermissionDenied,
)


@contextmanager
def _closed_connection(path):
    con = sqlite3.connect(path)
    try:
        with con:
            yield con
    finally:
        con.close()

class ExistingApprovalBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "bridge.sqlite3"
        init_permission_db(self.db)
        with _closed_connection(self.db) as con:
            con.execute("""
                CREATE TABLE approvals (
                    id TEXT PRIMARY KEY,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    note TEXT DEFAULT ''
                )
            """)
            con.execute(
                "INSERT INTO approvals(id,action,status,payload) VALUES(?,?,?,?)",
                ("a1", "search_approval", "approved",
                 json.dumps({"task_id":"t1","category":"project_search"}))
            )
            con.execute(
                "INSERT INTO approvals(id,action,status,payload) VALUES(?,?,?,?)",
                ("p1", "protected_file_change", "pending",
                 json.dumps({"path":"x.txt","content":"new",
                             "original_sha256":"abc"}))
            )
            con.commit()

    def tearDown(self):
        import gc, time
        gc.collect()
        for attempt in range(5):
            try:
                self.tmp.cleanup()
                break
            except PermissionError:
                if attempt == 4:
                    raise
                gc.collect()
                time.sleep(0.2)

    def test_existing_read_approval_and_audit(self):
        with _closed_connection(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN IMMEDIATE")
            result = authorize_existing_approval(
                con, "search", "read",
                {"task_id":"t1","category":"project_search"},
                "a1", "search_approval", "approved",
                {"task_id":"t1","category":"project_search"}
            )
            self.assertTrue(result["authorized"])
            con.commit()
        with _closed_connection(self.db) as con:
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM permission_audit").fetchone()[0],
                1
            )

    def test_payload_mismatch_rejected(self):
        with _closed_connection(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN IMMEDIATE")
            with self.assertRaises(PermissionDenied):
                authorize_existing_approval(
                    con, "search", "read", {"task_id":"wrong"},
                    "a1", "search_approval", "approved",
                    {"task_id":"wrong"}
                )
            con.rollback()

    def test_external_category_denied(self):
        with _closed_connection(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN IMMEDIATE")
            with self.assertRaises(PermissionDenied):
                authorize_existing_approval(
                    con, "external", "external", {"x":1},
                    "a1", "search_approval", "approved", {"task_id":"t1"}
                )
            con.rollback()

    def test_related_approval_is_bound(self):
        with _closed_connection(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN IMMEDIATE")
            result = authorize_existing_approval(
                con, "file-change", "protected_write",
                {"task":{"task_id":"t1"}}, "a1",
                "search_approval", "approved",
                {"task_id":"t1","category":"project_search"},
                related_approval={
                    "id":"p1",
                    "action":"protected_file_change",
                    "status":"pending",
                    "payload":{"path":"x.txt","content":"new",
                               "original_sha256":"abc"}
                }
            )
            self.assertTrue(result["authorized"])
            con.commit()

    def test_related_payload_mismatch_rejected(self):
        with _closed_connection(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN IMMEDIATE")
            with self.assertRaises(PermissionDenied):
                authorize_existing_approval(
                    con, "file-change", "protected_write",
                    {"task":{"task_id":"t1"}}, "a1",
                    "search_approval", "approved",
                    {"task_id":"t1","category":"project_search"},
                    related_approval={
                        "id":"p1",
                        "action":"protected_file_change",
                        "status":"pending",
                        "payload":{"path":"other.txt"}
                    }
                )
            con.rollback()

if __name__ == "__main__":
    unittest.main()
