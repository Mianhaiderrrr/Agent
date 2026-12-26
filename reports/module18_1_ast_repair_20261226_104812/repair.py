import ast, sys, os, hashlib, tempfile, subprocess
from pathlib import Path

root = Path(sys.argv[1])
report = Path(sys.argv[2])
bridge = root / "app/agent_approval_bridge.py"
tests = root / "tests/test_agent_approval_bridge.py"

original_bridge = bridge.read_bytes()
original_tests = tests.read_bytes()

( report / "agent_approval_bridge.py.bak").write_bytes(original_bridge)
( report / "test_agent_approval_bridge.py.bak").write_bytes(original_tests)

def atomic(path, data):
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
    atomic(bridge, original_bridge)
    atomic(tests, original_tests)

try:
    source = original_bridge.decode("utf-8-sig")
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)

    class_node = next(
        n for n in tree.body
        if isinstance(n, ast.ClassDef) and n.name == "AgentApprovalBridge"
    )
    method = next(
        n for n in class_node.body
        if isinstance(n, ast.FunctionDef) and n.name == "validate"
    )

    replacement = r'''
    def validate(
        self,
        *,
        agent_id: str,
        approver_id: str,
        approval_id: str,
        category: str,
        legacy_task_id: str,
    ) -> bool:
        try:
            validate_approval_actor(agent_id, approver_id)
        except AgentPolicyError as exc:
            raise AgentApprovalBridgeError(str(exc)) from None

        if category not in self.REQUIRED_ACTIONS:
            raise AgentApprovalBridgeError("Unsupported approval category.")

        if not isinstance(legacy_task_id, str) or not legacy_task_id.strip():
            raise AgentApprovalBridgeError("Legacy task reference is required.")

        expected_action, expected_status = self.REQUIRED_ACTIONS[category]
        con = self._connection_factory()

        try:
            con.row_factory = sqlite3.Row
            row = con.execute(
                "SELECT * FROM approvals WHERE id = ?",
                (approval_id,),
            ).fetchone()

            if row is None:
                raise AgentApprovalBridgeError("Approval record not found.")

            if (
                self._row_value(row, "action") != expected_action
                or self._row_value(row, "status") != expected_status
            ):
                raise AgentApprovalBridgeError("Approval action or status mismatch.")

            payload = self._payload(self._row_value(row, "payload"))

            if str(payload.get("task_id", "")) != legacy_task_id:
                raise AgentApprovalBridgeError("Approval task reference mismatch.")

            if "category" in payload and payload["category"] != category:
                raise AgentApprovalBridgeError("Approval payload category mismatch.")

            task = con.execute(
                "SELECT * FROM tasks WHERE id = ?",
                (legacy_task_id,),
            ).fetchone()

            if task is None:
                raise AgentApprovalBridgeError("Legacy task not found.")

            if self._row_value(task, "status") != "ready_for_execution":
                raise AgentApprovalBridgeError("Legacy task is not approved for execution.")

            detail = self._row_value(task, "detail")
            if not isinstance(detail, str):
                raise AgentApprovalBridgeError("Legacy task plan is unavailable.")

            expected_hash = hashlib.sha256(detail.encode("utf-8")).hexdigest()
            if payload.get("plan_sha256") != expected_hash:
                raise AgentApprovalBridgeError("Approval plan hash mismatch.")

            try:
                plan = json.loads(detail)
            except (TypeError, ValueError):
                raise AgentApprovalBridgeError("Legacy task plan is invalid.") from None

            if not isinstance(plan, dict) or plan.get("category") != category:
                raise AgentApprovalBridgeError("Legacy task category mismatch.")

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

                actual_hash = hashlib.sha256(
                    protected_raw.encode("utf-8")
                ).hexdigest()

                if actual_hash != staged_hash:
                    raise AgentApprovalBridgeError("Protected staged payload hash mismatch.")

            return True

        except sqlite3.Error:
            raise AgentApprovalBridgeError(
                "Approval database validation failed."
            ) from None
        finally:
            con.close()
'''

    replacement = replacement.lstrip("\n")
    new_lines = (
        lines[:method.lineno - 1]
        + [line + "\n" for line in replacement.rstrip().splitlines()]
        + lines[method.end_lineno:]
    )
    updated = "".join(new_lines)
    ast.parse(updated)

    test_source = original_tests.decode("utf-8-sig")
    test_tree = ast.parse(test_source)
    test_class = next(
        n for n in test_tree.body
        if isinstance(n, ast.ClassDef) and n.name == "ApprovalBridgeTests"
    )

    # Add category to existing valid fixture without relying on whitespace.
    test_lines = test_source.splitlines(keepends=True)
    insert = None
    for node in ast.walk(test_class):
        if isinstance(node, ast.Dict):
            keys = [
                k.value for k in node.keys
                if isinstance(k, ast.Constant) and isinstance(k.value, str)
            ]
            if "task_id" in keys and "plan_sha256" in keys:
                insert = node
                break

    if insert is None:
        raise RuntimeError("Approval fixture payload dictionary not found.")

    # Locate the JSON dictionary used by setUp's initial approval.
    set_up = next(n for n in test_class.body if isinstance(n, ast.FunctionDef) and n.name == "setUp")
    candidates = [
        n for n in ast.walk(set_up)
        if isinstance(n, ast.Dict)
        and any(isinstance(k, ast.Constant) and k.value == "task_id" for k in n.keys)
    ]
    if not candidates:
        raise RuntimeError("setUp approval payload dictionary missing.")

    payload_dict = candidates[-1]
    payload_lines = test_lines[payload_dict.lineno - 1:payload_dict.end_lineno]
    payload_text = "".join(payload_lines)

    if '"category"' not in payload_text:
        # Rebuild just this literal dictionary from its AST source range.
        segment = ast.get_source_segment(test_source, payload_dict)
        if segment is None:
            raise RuntimeError("Cannot locate fixture dictionary source.")
        changed = segment[:-1] + ', "category": self.category}'
        test_source = test_source.replace(segment, changed, 1)

    if "test_valid_file_change_protected_approval" not in test_source:
        extra = r'''

    def _prepare_file_change_case(self):
        con = sqlite3.connect(self.db)
        self.category = "file_change"
        self.approval_id = "file-approval-1"

        detail = json.dumps({
            "version": 1,
            "status": "planned",
            "category": "file_change",
            "title": "Protected file change",
            "request": "Validate staged file change",
            "steps": ["Validate staged change"],
            "requires_user_approval": True,
            "execution": {
                "performed": False,
                "commands_executed": False,
                "files_modified": False
            }
        }, separators=(",", ":"))

        con.execute(
            "UPDATE tasks SET detail=?,status=? WHERE id=?",
            (detail, "ready_for_execution", self.task_id)
        )

        staged = json.dumps({
            "path": "sample.txt",
            "content": "test content",
            "original_sha256": "a" * 64
        })

        con.execute(
            "INSERT INTO approvals VALUES (?,?,?,?)",
            ("protected-1", "protected_file_change", "pending", staged)
        )

        con.execute(
            "INSERT INTO approvals VALUES (?,?,?,?)",
            (
                self.approval_id,
                "file_change_execution_authorization",
                "approved_for_file_change_execution",
                json.dumps({
                    "task_id": self.task_id,
                    "plan_sha256": hashlib.sha256(detail.encode()).hexdigest(),
                    "protected_change_approval_id": "protected-1",
                    "staged_payload_sha256": hashlib.sha256(staged.encode()).hexdigest()
                })
            )
        )
        con.commit()
        con.close()

    def test_valid_file_change_protected_approval(self):
        self._prepare_file_change_case()
        self.assertTrue(self.validate())

    def test_rejects_missing_protected_approval(self):
        self._prepare_file_change_case()
        con = sqlite3.connect(self.db)
        con.execute("DELETE FROM approvals WHERE id='protected-1'")
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_wrong_protected_action(self):
        self._prepare_file_change_case()
        con = sqlite3.connect(self.db)
        con.execute("UPDATE approvals SET action='wrong' WHERE id='protected-1'")
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_non_pending_protected_approval(self):
        self._prepare_file_change_case()
        con = sqlite3.connect(self.db)
        con.execute("UPDATE approvals SET status='rejected' WHERE id='protected-1'")
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_staged_payload_hash_mismatch(self):
        self._prepare_file_change_case()
        con = sqlite3.connect(self.db)
        con.execute(
            "UPDATE approvals SET payload='{}' WHERE id='protected-1'"
        )
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()
'''
        marker = "\n\nif __name__ == '__main__':"
        if marker not in test_source:
            marker = '\n\nif __name__ == "__main__":'
        if marker not in test_source:
            raise RuntimeError("Test insertion marker not found.")
        test_source = test_source.replace(marker, extra + marker, 1)

    ast.parse(test_source)

    bom_b = b"\xef\xbb\xbf" if originals[bridge].startswith(b"\xef\xbb\xbf") else b""
    bom_t = b"\xef\xbb\xbf" if originals[tests].startswith(b"\xef\xbb\xbf") else b""

    atomic(bridge, bom_b + updated.encode())
    atomic(tests, bom_t + test_source.encode())

    commands = [
        ["-m", "unittest", "discover", "-s", "tests", "-p", "test_agent_approval_bridge.py"],
        ["-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
    ]

    for i, args in enumerate(commands, 1):
        result = subprocess.run(
            [sys.executable, *args],
            cwd=root,
            capture_output=True,
            text=True,
            errors="replace"
        )
        (report / f"test_{i}.log").write_text(
            result.stdout + "\n" + result.stderr,
            encoding="utf-8"
        )
        print(f"TEST_{i}_EXIT={result.returncode}")
        print("\n".join(
            line for line in (result.stdout + result.stderr).splitlines()
            if line.startswith(("Ran ", "OK", "FAILED", "ERROR"))
        ))
        if result.returncode:
            raise RuntimeError(f"Test {i} failed.")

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
