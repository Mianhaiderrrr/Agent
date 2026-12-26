import os
import sys
import hashlib
import tempfile
import subprocess
from pathlib import Path

root = Path(sys.argv[1])
report = Path(sys.argv[2])

bridge = root / "app" / "agent_approval_bridge.py"
tests = root / "tests" / "test_agent_approval_bridge.py"

originals = {
    bridge: bridge.read_bytes(),
    tests: tests.read_bytes(),
}

def atomic_write(path, data):
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def rollback():
    for path, data in originals.items():
        atomic_write(path, data)

try:
    for path, data in originals.items():
        (report / (path.name + ".bak")).write_bytes(data)

    b = originals[bridge].decode("utf-8-sig")
    t = originals[tests].decode("utf-8-sig")

    category_marker = (
        '            payload = self._payload(self._row_value(row, "payload"))\n'
    )

    category_code = '''            payload = self._payload(self._row_value(row, "payload"))

            if category != "file_change" and payload.get("category") != category:
                raise AgentApprovalBridgeError("Approval payload category mismatch.")

            if "category" in payload and payload.get("category") != category:
                raise AgentApprovalBridgeError("Approval payload category mismatch.")
'''

    if "Approval payload category mismatch." not in b:
        if category_marker not in b:
            raise RuntimeError("Category insertion point not found.")
        b = b.replace(category_marker, category_code, 1)

    return_marker = "            return True\n"

    protected_code = '''
            if category == "file_change":
                protected_id = payload.get("protected_change_approval_id")
                staged_hash = payload.get("staged_payload_sha256")

                if not isinstance(protected_id, str) or not protected_id.strip():
                    raise AgentApprovalBridgeError("Protected approval reference is missing.")

                if (
                    not isinstance(staged_hash, str)
                    or len(staged_hash) != 64
                    or any(c not in "0123456789abcdef" for c in staged_hash.lower())
                ):
                    raise AgentApprovalBridgeError("Protected payload hash is invalid.")

                protected = con.execute(
                    "SELECT * FROM approvals WHERE id = ?",
                    (protected_id,),
                ).fetchone()

                if protected is None:
                    raise AgentApprovalBridgeError("Protected approval record not found.")

                if self._row_value(protected, "action") != "protected_file_change":
                    raise AgentApprovalBridgeError("Protected approval action mismatch.")

                if self._row_value(protected, "status") != "pending":
                    raise AgentApprovalBridgeError("Protected approval is no longer pending.")

                protected_raw = self._row_value(protected, "payload")
                protected_payload = self._payload(protected_raw)

                if not all(
                    isinstance(protected_payload.get(key), str)
                    for key in ("path", "content", "original_sha256")
                ):
                    raise AgentApprovalBridgeError("Protected payload fields are invalid.")

                actual_staged_hash = hashlib.sha256(
                    protected_raw.encode("utf-8")
                ).hexdigest()

                if actual_staged_hash != staged_hash:
                    raise AgentApprovalBridgeError("Protected staged payload hash mismatch.")

'''

    if "Protected staged payload hash mismatch." not in b:
        if b.count(return_marker) != 1:
            raise RuntimeError("Unique bridge return point not found.")
        b = b.replace(return_marker, protected_code + return_marker, 1)

    # Existing project-search fixture now reflects the actual route contract.
    t = t.replace(
        'json.dumps({"task_id": self.task_id, "plan_sha256": digest})',
        'json.dumps({"task_id": self.task_id, "plan_sha256": digest, "category": self.category})'
    )

    # Keep the altered-plan test payload category consistent with its altered plan.
    t = t.replace(
        '"plan_sha256": digest\n            }), self.approval_id)',
        '"plan_sha256": digest,\n                "category": "project_analysis"\n            }), self.approval_id)'
    )

    new_tests = r'''

    def prepare_file_change_case(self):
        con = sqlite3.connect(self.db)
        self.category = "file_change"
        self.approval_id = "file-approval-1"

        detail = json.dumps({
            "version": 1,
            "status": "planned",
            "category": "file_change",
            "title": "Protected file change",
            "request": "Apply an approved staged change",
            "steps": ["Validate staged change"],
            "requires_user_approval": True,
            "execution": {
                "performed": False,
                "commands_executed": False,
                "files_modified": False
            }
        }, separators=(",", ":"))

        con.execute(
            "UPDATE tasks SET detail=?, status=? WHERE id=?",
            (detail, "ready_for_execution", self.task_id)
        )

        staged = json.dumps({
            "path": "example.txt",
            "content": "safe test content",
            "original_sha256": "a" * 64
        })

        protected_id = "protected-1"
        con.execute(
            "INSERT INTO approvals VALUES (?, ?, ?, ?)",
            (protected_id, "protected_file_change", "pending", staged)
        )

        digest = hashlib.sha256(detail.encode("utf-8")).hexdigest()
        staged_hash = hashlib.sha256(staged.encode("utf-8")).hexdigest()

        con.execute(
            "INSERT INTO approvals VALUES (?, ?, ?, ?)",
            (
                self.approval_id,
                "file_change_execution_authorization",
                "approved_for_file_change_execution",
                json.dumps({
                    "task_id": self.task_id,
                    "plan_sha256": digest,
                    "protected_change_approval_id": protected_id,
                    "staged_payload_sha256": staged_hash
                })
            )
        )

        con.commit()
        con.close()

    def test_rejects_approval_payload_category_mismatch(self):
        con = sqlite3.connect(self.db)
        payload = {
            "task_id": self.task_id,
            "plan_sha256": hashlib.sha256(self.detail.encode()).hexdigest(),
            "category": "testing"
        }
        con.execute(
            "UPDATE approvals SET payload=? WHERE id=?",
            (json.dumps(payload), self.approval_id)
        )
        con.commit()
        con.close()

        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_valid_file_change_protected_approval(self):
        self.prepare_file_change_case()
        self.assertTrue(self.validate())

    def test_rejects_missing_protected_approval(self):
        self.prepare_file_change_case()
        con = sqlite3.connect(self.db)
        con.execute(
            "DELETE FROM approvals WHERE id=?",
            ("protected-1",)
        )
        con.commit()
        con.close()

        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_wrong_protected_action(self):
        self.prepare_file_change_case()
        con = sqlite3.connect(self.db)
        con.execute(
            "UPDATE approvals SET action=? WHERE id=?",
            ("other_action", "protected-1")
        )
        con.commit()
        con.close()

        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_non_pending_protected_approval(self):
        self.prepare_file_change_case()
        con = sqlite3.connect(self.db)
        con.execute(
            "UPDATE approvals SET status=? WHERE id=?",
            ("rejected", "protected-1")
        )
        con.commit()
        con.close()

        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_staged_payload_hash_mismatch(self):
        self.prepare_file_change_case()
        con = sqlite3.connect(self.db)
        con.execute(
            "UPDATE approvals SET payload=? WHERE id=?",
            (json.dumps({
                "path": "changed.txt",
                "content": "changed content",
                "original_sha256": "a" * 64
            }), "protected-1")
        )
        con.commit()
        con.close()

        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_missing_protected_payload_fields(self):
        self.prepare_file_change_case()
        con = sqlite3.connect(self.db)
        malformed = json.dumps({"path": "example.txt"})
        con.execute(
            "UPDATE approvals SET payload=? WHERE id=?",
            (malformed, "protected-1")
        )
        con.commit()
        con.close()

        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()
'''

    if "test_valid_file_change_protected_approval" not in t:
        insertion = '\n\nif __name__ == "__main__":'
        if insertion not in t:
            raise RuntimeError("Test class insertion point not found.")
        t = t.replace(insertion, new_tests + insertion, 1)

    # Preserve existing BOM convention.
    bridge_bom = originals[bridge].startswith(b"\xef\xbb\xbf")
    tests_bom = originals[tests].startswith(b"\xef\xbb\xbf")

    bridge_data = (b"\xef\xbb\xbf" if bridge_bom else b"") + b.encode("utf-8")
    tests_data = (b"\xef\xbb\xbf" if tests_bom else b"") + t.encode("utf-8")

    atomic_write(bridge, bridge_data)
    atomic_write(tests, tests_data)

    import ast
    ast.parse(bridge_data.decode("utf-8-sig"))
    ast.parse(tests_data.decode("utf-8-sig"))

    print("PATCH=APPLIED")
    print("CATEGORY_VALIDATION=ADDED")
    print("PROTECTED_APPROVAL_VALIDATION=ADDED")
    print("PROTECTED_HASH_VALIDATION=ADDED")

    commands = [
        [sys.executable, "-m", "unittest", "discover",
         "-s", "tests", "-p", "test_agent_approval_bridge.py"],
        [sys.executable, "-m", "unittest", "discover",
         "-s", "tests", "-p", "test_*.py"],
    ]

    for index, command in enumerate(commands, 1):
        result = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        (report / f"test_{index}_stdout.txt").write_text(
            result.stdout, encoding="utf-8"
        )
        (report / f"test_{index}_stderr.txt").write_text(
            result.stderr, encoding="utf-8"
        )

        print(f"TEST_{index}_EXIT={result.returncode}")
        print("\n".join(
            line for line in (result.stdout + result.stderr).splitlines()
            if line.startswith(("Ran ", "OK", "FAILED", "ERROR"))
        ))

        if result.returncode != 0:
            raise RuntimeError(f"Test stage {index} failed.")

    print("BRIDGE_TESTS=PASS")
    print("FULL_REGRESSION=PASS")
    print("PRODUCTION_FILES_MODIFIED=YES")
    print("BRIDGE_SHA256=" + hashlib.sha256(bridge.read_bytes()).hexdigest())
    print("TEST_SHA256=" + hashlib.sha256(tests.read_bytes()).hexdigest())

except Exception as exc:
    rollback()
    print("ROLLBACK=RESTORED")
    print("FAILURE=" + str(exc))
    sys.exit(1)
