import os, sys, json, shutil, hashlib, unittest
from pathlib import Path
from datetime import datetime

root = Path(r"C:\CreatorStudioAI\agent")
app, tests = root / "app", root / "tests"
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
audit = root / "reports" / ("stage16g2_" + stamp)
backup = audit / "backup"
backup.mkdir(parents=True)

files = [
    app / "permission_engine.py",
    app / "task_executor.py",
    app / "project_analysis_executor.py",
    app / "testing_executor.py",
    app / "file_change_executor.py",
]
new_test = tests / "test_permission_executor_bridge.py"

if new_test.exists():
    raise RuntimeError("Bridge test already exists; refusing overwrite.")

original = {p: p.read_bytes() for p in files}
for p, raw in original.items():
    shutil.copy2(p, backup / (p.name + ".bak"))

try:
    src = {p: raw.decode("utf-8-sig") for p, raw in original.items()}
    boms = {p: raw.startswith(b"\xef\xbb\xbf") for p, raw in original.items()}

    def insert_once(path, anchor, addition, label):
        count = src[path].count(anchor)
        if count != 1:
            raise RuntimeError(f"{label}: expected one anchor, found {count}")
        src[path] = src[path].replace(anchor, addition + anchor, 1)

    # Add transaction-aware validation/audit bridge.
    p = app / "permission_engine.py"
    helper = '''

def authorize_existing_approval(
    con, action, category, details, approval_id,
    expected_action, expected_status, expected_payload,
    related_approval=None
):
    """Validate and audit an existing workflow approval in its transaction."""
    policy = classify_action(category)
    digest = _details_hash(details)
    now = time.time()

    def matches(row, action_name, status, expected):
        if row is None:
            return False
        if row["action"] != action_name or row["status"] != status:
            return False
        try:
            payload = json.loads(row["payload"])
        except (ValueError, TypeError):
            return False
        return (
            isinstance(payload, dict)
            and isinstance(expected, dict)
            and all(payload.get(k) == v for k, v in expected.items())
        )

    source = con.execute(
        "SELECT * FROM approvals WHERE id=?", (approval_id,)
    ).fetchone()

    valid = bool(policy["allowed"]) and matches(
        source, expected_action, expected_status, expected_payload
    )

    if valid and related_approval is not None:
        related = con.execute(
            "SELECT * FROM approvals WHERE id=?",
            (related_approval["id"],)
        ).fetchone()
        valid = matches(
            related,
            related_approval["action"],
            related_approval["status"],
            related_approval["expected_payload"],
        )

    decision = "approved" if valid else "denied"
    _audit(con, action, category, policy, decision, approval_id, digest, now)

    if not valid:
        raise PermissionDenied("Existing approval failed permission-boundary validation.")

    return {
        "authorized": True,
        "action": action,
        "category": category,
        "decision": decision,
        "approval_id": approval_id,
    }

'''
    insert_once(p, "def audit_history(", helper, "Permission bridge")

    # Project search.
    p = app / "task_executor.py"
    addition = '''        from app.permission_engine import authorize_existing_approval, PermissionDenied
        try:
            authorize_existing_approval(
                con, "project_search.execute", "read",
                {"task_id": task_id, "plan_sha256": digest,
                 "category": "project_search",
                 "scope": "read_only_local_project_index"},
                approval["id"], "project_search_execution_authorization",
                "approved_for_read_only_execution",
                {"task_id": task_id, "plan_sha256": digest,
                 "category": "project_search",
                 "scope": "read_only_local_project_index"},
            )
        except PermissionDenied as exc:
            raise TaskExecutionError(403, str(exc))

'''
    insert_once(
        p,
        '''        claim = con.execute(
            "UPDATE tasks SET status='executing',result=? WHERE id=? AND status='ready_for_execution'",''',
        addition,
        "Project-search boundary"
    )

    # Project analysis.
    p = app / "project_analysis_executor.py"
    addition = '''        from app.permission_engine import authorize_existing_approval, PermissionDenied
        try:
            authorize_existing_approval(
                con, "project_analysis.execute", "read",
                {"task_id": task_id, "plan_sha256": plan_hash,
                 "category": "project_analysis",
                 "scope": "read_only_project_intelligence"},
                approval["id"], "project_analysis_execution_authorization",
                "approved_for_read_only_execution",
                {"task_id": task_id, "plan_sha256": plan_hash,
                 "category": "project_analysis",
                 "scope": "read_only_project_intelligence"},
            )
        except PermissionDenied as exc:
            raise ProjectAnalysisError(403, str(exc))

'''
    insert_once(
        p,
        '''        claim = con.execute(
            "UPDATE tasks SET status='executing',result=? "''',
        addition,
        "Project-analysis boundary"
    )

    # Fixed approved testing allowlist.
    p = app / "testing_executor.py"
    addition = '''        from app.permission_engine import authorize_existing_approval, PermissionDenied
        try:
            authorize_existing_approval(
                con, "testing.execute", "local_write",
                {"task_id": task_id, "plan_sha256": digest,
                 "category": "testing",
                 "scope": "approved_unittest_allowlist"},
                approval["id"], ACTION, APPROVED,
                {"task_id": task_id, "plan_sha256": digest,
                 "category": "testing",
                 "scope": "approved_unittest_allowlist"},
            )
        except PermissionDenied as exc:
            raise TestingExecutionError(403, str(exc))

'''
    insert_once(
        p,
        '''        claimed = con.execute(
            "UPDATE tasks SET status='executing',result=? WHERE id=? AND status='ready_for_execution'",''',
        addition,
        "Testing boundary"
    )

    # Protected file change: both approvals are validated before reservation.
    p = app / "file_change_executor.py"
    addition = '''            from app.permission_engine import authorize_existing_approval, PermissionDenied
            try:
                authorize_existing_approval(
                    con, "file_change.execute", "protected_write",
                    {
                        "task_id": task_id,
                        "plan_sha256": plan_hash,
                        "category": "file_change",
                        "protected_change_approval_id": protected_id,
                        "staged_payload_sha256": staged_hash,
                    },
                    task_approval["id"], ACTION, APPROVED,
                    {
                        "task_id": task_id,
                        "plan_sha256": plan_hash,
                        "protected_change_approval_id": protected_id,
                        "staged_payload_sha256": staged_hash,
                    },
                    related_approval={
                        "id": protected_id,
                        "action": PROTECTED_ACTION,
                        "status": "pending",
                        "expected_payload": {
                            "path": staged["path"],
                            "content": staged["content"],
                            "original_sha256": staged["original_sha256"],
                        },
                    },
                )
            except PermissionDenied as exc:
                raise FileChangeExecutionError(403, str(exc))

'''
    insert_once(
        p,
        "            # Reserve both approvals and the task in one transaction.",
        addition,
        "Protected-write boundary"
    )

    test_code = r'''import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.permission_engine import (
    init_permission_db, authorize_existing_approval,
    audit_history, PermissionDenied
)

class PermissionBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "bridge.sqlite3"
        con = sqlite3.connect(self.db)
        con.execute("""CREATE TABLE approvals (
            id TEXT PRIMARY KEY, created_at TEXT, status TEXT,
            action TEXT, payload TEXT, note TEXT
        )""")
        con.commit()
        con.close()
        init_permission_db(self.db)
        self.con = sqlite3.connect(self.db)
        self.con.row_factory = sqlite3.Row

    def tearDown(self):
        self.con.close()
        self.temp.cleanup()

    def add(self, aid, action, status, payload):
        self.con.execute(
            "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
            (aid, "now", status, action, json.dumps(payload), "")
        )
        self.con.commit()

    def call(self, category="read", related=None):
        return authorize_existing_approval(
            self.con, "test.execute", category,
            {"task_id": "t1", "plan_sha256": "abc"},
            "a1", "test_execution_authorization", "approved",
            {"task_id": "t1", "plan_sha256": "abc"},
            related_approval=related,
        )

    def seed(self):
        self.add("a1", "test_execution_authorization", "approved",
                 {"task_id": "t1", "plan_sha256": "abc"})

    def test_exact_existing_approval(self):
        self.seed()
        self.con.execute("BEGIN IMMEDIATE")
        result = self.call()
        self.con.commit()
        self.assertTrue(result["authorized"])
        self.assertEqual(audit_history(self.db)[0]["decision"], "approved")

    def test_wrong_action(self):
        self.add("a1", "wrong", "approved",
                 {"task_id": "t1", "plan_sha256": "abc"})
        with self.assertRaises(PermissionDenied):
            self.call()

    def test_wrong_status(self):
        self.add("a1", "test_execution_authorization", "pending",
                 {"task_id": "t1", "plan_sha256": "abc"})
        with self.assertRaises(PermissionDenied):
            self.call()

    def test_payload_mismatch(self):
        self.add("a1", "test_execution_authorization", "approved",
                 {"task_id": "t1", "plan_sha256": "different"})
        with self.assertRaises(PermissionDenied):
            self.call()

    def test_external_denied(self):
        self.seed()
        with self.assertRaises(PermissionDenied):
            self.call("external")

    def test_system_denied(self):
        self.seed()
        with self.assertRaises(PermissionDenied):
            self.call("system")

    def test_related_approval_binding(self):
        self.seed()
        self.add("p1", "protected_file_change", "pending",
                 {"path": "a.py", "content": "safe",
                  "original_sha256": "hash"})
        related = {
            "id": "p1", "action": "protected_file_change",
            "status": "pending",
            "expected_payload": {
                "path": "a.py", "content": "safe",
                "original_sha256": "hash"
            }
        }
        self.con.execute("BEGIN IMMEDIATE")
        self.call("protected_write", related)
        self.con.commit()
        self.assertEqual(audit_history(self.db)[0]["decision"], "approved")

    def test_related_payload_mismatch(self):
        self.seed()
        self.add("p1", "protected_file_change", "pending",
                 {"path": "a.py", "content": "changed",
                  "original_sha256": "hash"})
        related = {
            "id": "p1", "action": "protected_file_change",
            "status": "pending",
            "expected_payload": {
                "path": "a.py", "content": "safe",
                "original_sha256": "hash"
            }
        }
        with self.assertRaises(PermissionDenied):
            self.call("protected_write", related)

if __name__ == "__main__":
    unittest.main()
'''

    for p, text in src.items():
        compile(text, str(p), "exec")

    for p, text in src.items():
        data = text.encode("utf-8")
        if boms[p]:
            data = b"\xef\xbb\xbf" + data
        temp = p.with_suffix(p.suffix + ".stage16tmp")
        temp.write_bytes(data)
        os.replace(temp, p)

    new_test.write_text(test_code, encoding="utf-8")

    sys.path.insert(0, str(root))
    for p in app.glob("*.py"):
        compile(p.read_text(encoding="utf-8-sig"), str(p), "exec")
    print("PASS: APPLICATION_COMPILE")

    suite = unittest.defaultTestLoader.discover(
        str(tests), pattern="test_permission_executor_bridge.py"
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise RuntimeError("Bridge tests failed.")
    print("PASS: PERMISSION_BRIDGE_TESTS")

    suite = unittest.defaultTestLoader.discover(
        str(tests), pattern="test_*.py"
    )
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise RuntimeError("Full regression suite failed.")
    print("PASS: FULL_REGRESSION_SUITE")
    print("TESTS_RUN=" + str(result.testsRun))

    hashes = []
    for p in files + [new_test]:
        hashes.append(
            f"{p.relative_to(root)} SHA256={hashlib.sha256(p.read_bytes()).hexdigest()}"
        )
    (audit / "verification.txt").write_text(
        "\n".join(hashes) + "\nSTAGE16G2=PASS\n", encoding="utf-8"
    )
    print("BACKUP=" + str(backup))
    print("AUDIT=" + str(audit))
    print("PRODUCTION_SERVERS=UNCHANGED")
    print("STAGE16G2=PASS")

except Exception as exc:
    print("STAGE16G2_FAILED:", repr(exc))
    print("ROLLBACK=STARTED")
    for p, raw in original.items():
        temp = p.with_suffix(p.suffix + ".rollback")
        temp.write_bytes(raw)
        os.replace(temp, p)
    if new_test.exists():
        new_test.unlink()
    if any(p.read_bytes() != raw for p, raw in original.items()):
        raise RuntimeError("Rollback verification failed.")
    print("ROLLBACK=VERIFIED")
    raise