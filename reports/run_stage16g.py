import os, sys, shutil, hashlib, unittest, tempfile
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
app = root / "app"
tests = root / "tests"
stamp = __import__("datetime").datetime.now().strftime("%Y%m%d_%H%M%S")
audit = root / "reports" / ("stage16g_" + stamp)
backup = audit / "backup"
backup.mkdir(parents=True)
targets = [
    app / "permission_engine.py",
    app / "task_executor.py",
    app / "project_analysis_executor.py",
    app / "testing_executor.py",
    app / "file_change_executor.py",
]
new_test = tests / "test_permission_executor_bridge.py"
if new_test.exists():
    raise RuntimeError("Bridge test file already exists; refusing to overwrite.")

original = {}
for p in targets:
    if not p.is_file():
        raise RuntimeError(f"Missing source file: {p}")
    raw = p.read_bytes()
    original[p] = raw
    shutil.copy2(p, backup / (p.name + ".bak"))

try:
    sources = {p: raw.decode("utf-8-sig") for p, raw in original.items()}
    bom = {p: raw.startswith(b"\xef\xbb\xbf") for p, raw in original.items()}

    # Permission bridge: validates an existing explicit approval and audits
    # within the executor's already-open SQLite transaction.
    pe = app / "permission_engine.py"
    helper = '''

def authorize_existing_approval(
    con, action, category, details, approval_id,
    expected_action, expected_status, expected_payload,
    related_approval=None
):
    """Audit an already-validated workflow approval in its caller's transaction.

    This function never creates or consumes a second permission approval.
    The caller remains responsible for consuming the source approval atomically.
    """
    policy = classify_action(category)
    digest = _details_hash(details)
    now = time.time()
    decision = "denied"

    def matches(row, action_name, status, expected):
        if row is None or row["action"] != action_name or row["status"] != status:
            return False
        try:
            payload = json.loads(row["payload"])
        except (ValueError, TypeError):
            return False
        return isinstance(payload, dict) and all(
            payload.get(key) == value for key, value in expected.items()
        )

    source = con.execute(
        "SELECT * FROM approvals WHERE id=?", (approval_id,)
    ).fetchone()

    valid = (
        policy["allowed"]
        and matches(source, expected_action, expected_status, expected_payload)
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

    if valid:
        decision = "approved"

    _audit(
        con, action, category, policy, decision,
        approval_id, digest, now
    )

    if decision != "approved":
        raise PermissionDenied("Existing approval failed permission-boundary validation.")

    return {
        "authorized": True,
        "action": action,
        "category": category,
        "decision": decision,
        "approval_id": approval_id,
    }
'''
    if "def authorize_existing_approval(" in sources[pe]:
        raise RuntimeError("Permission bridge already exists.")
    anchor = "\ndef audit_history("
    if sources[pe].count(anchor) != 1:
        raise RuntimeError("Cannot uniquely locate permission-engine insertion point.")
    sources[pe] = sources[pe].replace(anchor, helper + anchor, 1)

    def replace_once(path, old, new, label):
        src = sources[path]
        count = src.count(old)
        if count != 1:
            raise RuntimeError(f"{label}: expected one insertion anchor, found {count}")
        sources[path] = src.replace(old, new, 1)

    # Project search: source approval is checked before this point.
    p = app / "task_executor.py"
    old = '''        claim = con.execute(
            "UPDATE tasks SET status='executing',result=? WHERE id=? AND status='ready_for_execution','''
    # Use a shorter stable anchor that includes the actual line ending.
    old = '''        claim = con.execute(
            "UPDATE tasks SET status='executing',result=? WHERE id=? AND status='ready_for_execution','''
    new = '''        from app.permission_engine import authorize_existing_approval, PermissionDenied
        try:
            authorize_existing_approval(
                con, "project_search.execute", "read",
                {"task_id": task_id, "plan_sha256": digest, "category": "project_search"},
                approval["id"], "project_search_execution_authorization",
                "approved_for_read_only_execution",
                {"task_id": task_id, "plan_sha256": digest, "category": "project_search"},
            )
        except PermissionDenied as exc:
            raise TaskExecutionError(403, str(exc))

''' + old
    # Match through the start of the SQL statement without assuming trailing text.
    anchor = '''        claim = con.execute(
            "UPDATE tasks SET status='executing',result=? WHERE id=? AND status='ready_for_execution','''
    if sources[p].count(anchor) != 1:
        # Alternate exact anchor from the inspected source.
        anchor = '''        claim = con.execute(
            "UPDATE tasks SET status='executing',result=? WHERE id=? AND status='ready_for_execution','''
    if sources[p].count(anchor) != 1:
        raise RuntimeError("Cannot locate project-search claim boundary.")
    sources[p] = sources[p].replace(anchor, new, 1)

    # Project analysis.
    p = app / "project_analysis_executor.py"
    anchor = '''        claim = con.execute(
            "UPDATE tasks SET status='executing',result=? "
            "WHERE id=? AND status='ready_for_execution','''
    if sources[p].count(anchor) != 1:
        raise RuntimeError("Cannot locate project-analysis claim boundary.")
    insert = '''        from app.permission_engine import authorize_existing_approval, PermissionDenied
        try:
            authorize_existing_approval(
                con, "project_analysis.execute", "read",
                {"task_id": task_id, "plan_sha256": plan_hash, "category": "project_analysis"},
                approval["id"], "project_analysis_execution_authorization",
                "approved_for_read_only_execution",
                {"task_id": task_id, "plan_sha256": plan_hash, "category": "project_analysis"},
            )
        except PermissionDenied as exc:
            raise ProjectAnalysisError(403, str(exc))

'''
    sources[p] = sources[p].replace(anchor, insert + anchor, 1)

    # Testing: fixed allowlist is an explicitly approved local execution.
    p = app / "testing_executor.py"
    anchor = '''        claimed = con.execute(
            "UPDATE tasks SET status='executing',result=? WHERE id=? AND status='ready_for_execution','''
    if sources[p].count(anchor) != 1:
        raise RuntimeError("Cannot locate testing claim boundary.")
    insert = '''        from app.permission_engine import authorize_existing_approval, PermissionDenied
        try:
            authorize_existing_approval(
                con, "testing.execute", "local_write",
                {"task_id": task_id, "plan_sha256": digest, "category": "testing",
                 "scope": "approved_unittest_allowlist"},
                approval["id"], ACTION, APPROVED,
                {"task_id": task_id, "plan_sha256": digest, "category": "testing",
                 "scope": "approved_unittest_allowlist"},
            )
        except PermissionDenied as exc:
            raise TestingExecutionError(403, str(exc))

'''
    sources[p] = sources[p].replace(anchor, insert + anchor, 1)

    # Protected file change: verify both approvals before atomically reserving them.
    p = app / "file_change_executor.py"
    anchor = '''            # Reserve both approvals and the task in one transaction.'''
    if sources[p].count(anchor) != 1:
        raise RuntimeError("Cannot locate protected-write reservation boundary.")
    insert = '''            from app.permission_engine import authorize_existing_approval, PermissionDenied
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
    sources[p] = sources[p].replace(anchor, insert + anchor, 1)

    # Permanent unit tests for approval binding and the permission boundary.
    test_source = r'''import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.permission_engine import (
    init_permission_db,
    authorize_existing_approval,
    audit_history,
    PermissionDenied,
)

class PermissionExecutorBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "test.sqlite3"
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

    def add_approval(self, aid, action, status, payload):
        self.con.execute(
            "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
            (aid, "now", status, action, json.dumps(payload), "test")
        )
        self.con.commit()

    def authorize(self, category="read", related=None):
        details = {"task_id": "task-1", "plan_sha256": "abc"}
        return authorize_existing_approval(
            self.con, "test.execute", category, details,
            "approval-1", "test_execution_authorization",
            "approved", {"task_id": "task-1", "plan_sha256": "abc"},
            related_approval=related,
        )

    def test_valid_existing_approval_is_audited(self):
        self.add_approval("approval-1", "test_execution_authorization",
                          "approved", {"task_id": "task-1", "plan_sha256": "abc"})
        self.con.execute("BEGIN IMMEDIATE")
        result = self.authorize()
        self.con.commit()
        self.assertTrue(result["authorized"])
        self.assertEqual(audit_history(self.db)[0]["decision"], "approved")

    def test_wrong_action_is_rejected(self):
        self.add_approval("approval-1", "different_action", "approved",
                          {"task_id": "task-1", "plan_sha256": "abc"})
        with self.assertRaises(PermissionDenied):
            self.authorize()

    def test_wrong_status_is_rejected(self):
        self.add_approval("approval-1", "test_execution_authorization",
                          "pending", {"task_id": "task-1", "plan_sha256": "abc"})
        with self.assertRaises(PermissionDenied):
            self.authorize()

    def test_plan_mismatch_is_rejected(self):
        self.add_approval("approval-1", "test_execution_authorization",
                          "approved", {"task_id": "task-1", "plan_sha256": "changed"})
        with self.assertRaises(PermissionDenied):
            self.authorize()

    def test_external_category_is_denied(self):
        self.add_approval("approval-1", "test_execution_authorization",
                          "approved", {"task_id": "task-1", "plan_sha256": "abc"})
        with self.assertRaises(PermissionDenied):
            self.authorize(category="external")

    def test_related_protected_approval_is_bound(self):
        self.add_approval("approval-1", "test_execution_authorization",
                          "approved", {"task_id": "task-1", "plan_sha256": "abc"})
        self.add_approval("protected-1", "protected_file_change", "pending",
                          {"path": "a.py", "content": "safe", "original_sha256": "hash"})
        related = {
            "id": "protected-1",
            "action": "protected_file_change",
            "status": "pending",
            "expected_payload": {
                "path": "a.py", "content": "safe", "original_sha256": "hash"
            },
        }
        self.con.execute("BEGIN IMMEDIATE")
        authorize_existing_approval(
            self.con, "file_change.execute", "protected_write",
            {"task_id": "task-1", "plan_sha256": "abc"},
            "approval-1", "test_execution_authorization", "approved",
            {"task_id": "task-1", "plan_sha256": "abc"},
            related_approval=related,
        )
        self.con.commit()
        self.assertEqual(audit_history(self.db)[0]["decision"], "approved")

    def test_related_protected_payload_mismatch_is_rejected(self):
        self.add_approval("approval-1", "test_execution_authorization",
                          "approved", {"task_id": "task-1", "plan_sha256": "abc"})
        self.add_approval("protected-1", "protected_file_change", "pending",
                          {"path": "a.py", "content": "changed", "original_sha256": "hash"})
        related = {
            "id": "protected-1",
            "action": "protected_file_change",
            "status": "pending",
            "expected_payload": {
                "path": "a.py", "content": "safe", "original_sha256": "hash"
            },
        }
        with self.assertRaises(PermissionDenied):
            authorize_existing_approval(
                self.con, "file_change.execute", "protected_write",
                {"task_id": "task-1", "plan_sha256": "abc"},
                "approval-1", "test_execution_authorization", "approved",
                {"task_id": "task-1", "plan_sha256": "abc"},
                related_approval=related,
            )

if __name__ == "__main__":
    unittest.main()
'''

    # Verify all patch outputs parse before writing.
    for path, src in sources.items():
        compile(src, str(path), "exec")

    # Atomic writes; preserve UTF-8 BOM where present.
    for path, src in sources.items():
        data = src.encode("utf-8")
        if bom[path]:
            data = b"\xef\xbb\xbf" + data
        tmp = path.with_suffix(path.suffix + ".stage16tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)

    new_test.write_text(test_source, encoding="utf-8")

    # Compile all app Python files (BOM-safe).
    app_files = list(app.glob("*.py"))
    for path in app_files:
        compile(path.read_text(encoding="utf-8-sig"), str(path), "exec")
    print("PASS: APPLICATION_COMPILE")

    # Dedicated bridge tests.
    sys.path.insert(0, str(root))
    suite = unittest.defaultTestLoader.discover(
        start_dir=str(tests),
        pattern="test_permission_executor_bridge.py"
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise RuntimeError("Permission bridge tests failed.")

    print("PASS: PERMISSION_BRIDGE_TESTS")

    # Full regression suite.
    suite = unittest.defaultTestLoader.discover(
        start_dir=str(tests),
        pattern="test_*.py"
    )
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise RuntimeError("Full regression suite failed.")

    print("PASS: FULL_REGRESSION_SUITE")
    print("TESTS_RUN=" + str(result.testsRun))

    # Record hashes and verify all intended files exist.
    report = []
    for path in targets + [new_test]:
        raw = path.read_bytes()
        report.append(f"{path.relative_to(root)} SHA256={hashlib.sha256(raw).hexdigest()}")
    (audit / "stage16g_verified.txt").write_text(
        "\n".join(report) + "\nSTAGE16G=PASS\n", encoding="utf-8"
    )
    print("PRODUCTION_SERVERS=UNCHANGED")
    print("BACKUP=" + str(backup))
    print("AUDIT=" + str(audit))
    print("STAGE16G=PASS")

except Exception as exc:
    print("STAGE16G_FAILED:", repr(exc))
    print("ROLLBACK=STARTED")
    for path, raw in original.items():
        tmp = path.with_suffix(path.suffix + ".rollback")
        tmp.write_bytes(raw)
        os.replace(tmp, path)
    if new_test.exists():
        new_test.unlink()
    for path, raw in original.items():
        if path.read_bytes() != raw:
            raise RuntimeError("Rollback verification failed: " + str(path))
    print("ROLLBACK=VERIFIED")
    raise