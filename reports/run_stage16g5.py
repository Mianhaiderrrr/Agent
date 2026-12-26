from pathlib import Path
from datetime import datetime
import ast, shutil, subprocess, sys, traceback

ROOT = Path(r"C:\CreatorStudioAI\agent")
FILES = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "tests/test_permission_executor_bridge.py",
]
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = ROOT / "reports" / f"stage16g5_backup_{stamp}"
backup.mkdir(parents=True, exist_ok=False)

originals = {}
created = []
changed = []

def read_source(rel):
    p = ROOT / rel
    raw = p.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    return raw.decode("utf-8-sig"), bom

def write_source(rel, source, bom):
    p = ROOT / rel
    data = source.encode("utf-8")
    if bom:
        data = b"\xef\xbb\xbf" + data
    temp = p.with_suffix(p.suffix + ".stage16g5.tmp")
    temp.write_bytes(data)
    temp.replace(p)

def save_backup(rel):
    p = ROOT / rel
    if p.exists():
        target = backup / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        originals[rel] = p.read_bytes()
    else:
        created.append(rel)

def rollback():
    print("ROLLBACK=STARTED")
    for rel, raw in originals.items():
        p = ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    for rel in created:
        p = ROOT / rel
        if p.exists():
            p.unlink()
    for rel, raw in originals.items():
        if (ROOT / rel).read_bytes() != raw:
            raise RuntimeError(f"Rollback mismatch: {rel}")
    for rel in created:
        if (ROOT / rel).exists():
            raise RuntimeError(f"Rollback did not remove new file: {rel}")
    print("ROLLBACK=VERIFIED")

def insert_before_line(source, lineno, addition):
    lines = source.splitlines(keepends=True)
    lines.insert(lineno - 1, addition)
    return "".join(lines)

helper = '''
def authorize_existing_approval(
    con, action, category, details, approval_id,
    expected_action, expected_status, expected_payload,
    related_approval=None
):
    """Validate existing execution consent and audit inside its transaction."""
    if not isinstance(action, str) or not action.strip():
        raise PermissionDenied("Invalid permission action.")
    if not isinstance(approval_id, str) or not approval_id:
        raise ApprovalRequired("Existing approval reference is required.")
    if not isinstance(expected_action, str) or not expected_action:
        raise PermissionDenied("Invalid expected approval action.")
    if not isinstance(expected_status, str) or not expected_status:
        raise PermissionDenied("Invalid expected approval status.")
    if not isinstance(expected_payload, dict):
        raise PermissionDenied("Expected approval payload must be an object.")

    policy = classify_action(category)
    digest = _details_hash(details)
    now = time.time()

    def validate(reference, action_name, status_name, fields):
        row = con.execute(
            "SELECT id, action, status, payload FROM approvals WHERE id=?",
            (reference,)
        ).fetchone()
        if row is None or row["action"] != action_name:
            return False
        if row["status"] != status_name:
            return False
        try:
            payload = json.loads(row["payload"])
        except Exception:
            return False
        if not isinstance(payload, dict):
            return False
        return all(payload.get(key) == value for key, value in fields.items())

    valid = policy["allowed"] and validate(
        approval_id, expected_action, expected_status, expected_payload
    )

    if related_approval is not None:
        if not isinstance(related_approval, dict):
            valid = False
        else:
            valid = valid and validate(
                related_approval.get("id"),
                related_approval.get("action"),
                related_approval.get("status"),
                related_approval.get("payload")
            )

    decision = "approved" if valid else "denied"
    _audit(con, action, category, policy, decision, approval_id, digest, now)

    if not valid:
        raise PermissionDenied("Existing execution approval validation failed.")

    return {
        "authorized": True,
        "action": action,
        "category": category,
        "decision": decision,
    }

'''

def patch_helper():
    rel = "app/permission_engine.py"
    source, bom = read_source(rel)
    tree = ast.parse(source)
    matches = [
        n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "audit_history"
    ]
    if len(matches) != 1:
        raise RuntimeError("Cannot uniquely locate audit_history.")
    if "def authorize_existing_approval(" in source:
        raise RuntimeError("Permission bridge already exists; refusing duplicate.")
    save_backup(rel)
    updated = insert_before_line(source, matches[0].lineno, helper + "\n")
    write_source(rel, updated, bom)
    changed.append(rel)
    print("PATCHED=permission_engine.py")

def patch_executor(rel, function_name, target_name, snippet):
    source, bom = read_source(rel)
    tree = ast.parse(source)
    funcs = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == function_name
    ]
    if len(funcs) != 1:
        raise RuntimeError(f"{rel}: cannot uniquely locate {function_name}")
    fn = funcs[0]
    assignments = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == target_name
                   for t in node.targets):
                assignments.append(node)
    if len(assignments) != 1:
        raise RuntimeError(f"{rel}: expected one {target_name} assignment")
    save_backup(rel)
    updated = insert_before_line(source, assignments[0].lineno, snippet)
    write_source(rel, updated, bom)
    changed.append(rel)
    print(f"PATCHED={rel}")

def patch_file_change():
    rel = "app/file_change_executor.py"
    source, bom = read_source(rel)
    tree = ast.parse(source)
    funcs = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "execute_file_change"
    ]
    if len(funcs) != 1:
        raise RuntimeError("Cannot uniquely locate execute_file_change.")
    assignments = []
    for node in ast.walk(funcs[0]):
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "a"
                   for t in node.targets):
                assignments.append(node)
    if len(assignments) != 1:
        raise RuntimeError("Cannot uniquely locate file-change reservation.")
    snippet = '''
            from app.permission_engine import authorize_existing_approval
            task_expected = {
                "task_id": task_id,
                "plan_sha256": plan_hash,
                "protected_change_approval_id": protected_id,
                "staged_payload_sha256": staged_hash,
            }
            protected_expected = {
                "path": staged["path"],
                "content": staged["content"],
                "original_sha256": staged["original_sha256"],
            }
            authorize_existing_approval(
                con,
                "execute_file_change",
                "protected_write",
                {
                    "task_approval": task_expected,
                    "protected_approval": protected_expected,
                },
                task_approval["id"],
                ACTION,
                APPROVED,
                task_expected,
                related_approval={
                    "id": protected_id,
                    "action": PROTECTED_ACTION,
                    "status": "pending",
                    "payload": protected_expected,
                },
            )

'''
    save_backup(rel)
    updated = insert_before_line(source, assignments[0].lineno, snippet)
    write_source(rel, updated, bom)
    changed.append(rel)
    print("PATCHED=file_change_executor.py")

test_source = r'''
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.permission_engine import (
    init_permission_db,
    authorize_existing_approval,
    PermissionDenied,
)

class ExistingApprovalBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "bridge.sqlite3"
        init_permission_db(self.db)
        with sqlite3.connect(self.db) as con:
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
        with sqlite3.connect(self.db) as con:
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
        with sqlite3.connect(self.db) as con:
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM permission_audit").fetchone()[0],
                1
            )

    def test_payload_mismatch_rejected(self):
        with sqlite3.connect(self.db) as con:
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
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN IMMEDIATE")
            with self.assertRaises(PermissionDenied):
                authorize_existing_approval(
                    con, "external", "external", {"x":1},
                    "a1", "search_approval", "approved", {"task_id":"t1"}
                )
            con.rollback()

    def test_related_approval_is_bound(self):
        with sqlite3.connect(self.db) as con:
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
        with sqlite3.connect(self.db) as con:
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
'''

try:
    for rel in FILES:
        save_backup(rel)

    patch_helper()

    patch_executor(
        "app/task_executor.py", "execute_project_search", "claim",
        '''
        from app.permission_engine import authorize_existing_approval
        authorize_existing_approval(
            con, "execute_project_search", "read", payload,
            approval["id"], "project_search_execution_authorization",
            "approved_for_read_only_execution",
            {"task_id": task_id, "plan_sha256": digest,
             "category": "project_search"}
        )
'''
    )

    patch_executor(
        "app/project_analysis_executor.py", "execute_project_analysis", "claim",
        '''
        from app.permission_engine import authorize_existing_approval
        authorize_existing_approval(
            con, "execute_project_analysis", "read", payload,
            approval["id"], "project_analysis_execution_authorization",
            "approved_for_read_only_execution",
            {"task_id": task_id, "plan_sha256": plan_hash,
             "category": "project_analysis"}
        )
'''
    )

    patch_executor(
        "app/testing_executor.py", "execute_testing", "claimed",
        '''
        from app.permission_engine import authorize_existing_approval
        authorize_existing_approval(
            con, "execute_testing", "local_write", payload,
            approval["id"], ACTION, APPROVED,
            {"task_id": task_id, "plan_sha256": digest,
             "category": "testing",
             "scope": "approved_unittest_allowlist"}
        )
'''
    )

    patch_file_change()

    test_path = ROOT / "tests/test_permission_executor_bridge.py"
    test_path.parent.mkdir(parents=True, exist_ok=True)
    test_path.write_text(test_source.lstrip(), encoding="utf-8")
    print("CREATED=tests/test_permission_executor_bridge.py")

    compile_files = [ROOT / rel for rel in FILES if rel.endswith(".py")]
    for path in compile_files:
        compile(path.read_text(encoding="utf-8-sig"), str(path), "exec")
    print("PASS=PYTHON_COMPILE")

    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover",
         "-s", "tests", "-p", "test_permission_executor_bridge.py"],
        cwd=str(ROOT),
        capture_output=True, text=True, timeout=120
    )
    print(result.stdout[-5000:])
    if result.returncode:
        print(result.stderr[-3000:])
        raise RuntimeError("Permission bridge tests failed.")
    print("PASS=BRIDGE_TESTS")

    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover",
         "-s", "tests", "-p", "test_*.py"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=240
    )
    print(result.stdout[-7000:])
    if result.returncode:
        print(result.stderr[-4000:])
        raise RuntimeError("Full regression suite failed.")
    print("PASS=FULL_REGRESSION")

    print("BACKUP_DIR=" + str(backup))
    print("CHANGED_FILES=" + ",".join(changed))
    print("STAGE16G5=PASS")

except Exception as exc:
    print("STAGE16G5_FAILED:", repr(exc))
    traceback.print_exc()
    rollback()
    sys.exit(1)