import ast, sys, os, hashlib, tempfile, subprocess
from pathlib import Path

root, report = Path(sys.argv[1]), Path(sys.argv[2])
bridge = root / "app/agent_approval_bridge.py"
tests = root / "tests/test_agent_approval_bridge.py"
b0, t0 = bridge.read_bytes(), tests.read_bytes()
(report / "bridge.before").write_bytes(b0)
(report / "tests.before").write_bytes(t0)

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

def restore():
    atomic(bridge, b0)
    atomic(tests, t0)

def bom(data):
    return b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""

try:
    bs = b0.decode("utf-8-sig")
    ts = t0.decode("utf-8-sig")
    bt, tt = ast.parse(bs), ast.parse(ts)

    cls = next(n for n in bt.body if isinstance(n, ast.ClassDef) and n.name == "AgentApprovalBridge")
    method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "validate")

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
                "SELECT * FROM approvals WHERE id = ?", (approval_id,)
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

            if category != "file_change" and payload.get("category") != category:
                raise AgentApprovalBridgeError("Approval payload category mismatch.")

            task = con.execute(
                "SELECT * FROM tasks WHERE id = ?", (legacy_task_id,)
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
                    "SELECT * FROM approvals WHERE id = ?", (protected_id,)
                ).fetchone()
                if protected is None:
                    raise AgentApprovalBridgeError("Protected approval record not found.")
                if self._row_value(protected, "action") != "protected_file_change":
                    raise AgentApprovalBridgeError("Protected approval action mismatch.")
                if self._row_value(protected, "status") != "pending":
                    raise AgentApprovalBridgeError("Protected approval is no longer pending.")

                raw = self._row_value(protected, "payload")
                protected_payload = self._payload(raw)
                if not all(
                    isinstance(protected_payload.get(k), str)
                    for k in ("path", "content", "original_sha256")
                ):
                    raise AgentApprovalBridgeError("Protected payload fields are invalid.")
                if not isinstance(raw, str):
                    raise AgentApprovalBridgeError("Protected payload encoding is invalid.")

                actual_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
                if actual_hash != staged_hash:
                    raise AgentApprovalBridgeError("Protected staged payload hash mismatch.")

            return True
        except sqlite3.Error:
            raise AgentApprovalBridgeError("Approval database validation failed.") from None
        finally:
            con.close()
'''
    replacement = replacement.strip("\n")
    blines = bs.splitlines(keepends=True)
    new_bridge = "".join(
        blines[:method.lineno - 1]
        + [line + "\n" for line in replacement.splitlines()]
        + blines[method.end_lineno:]
    )
    ast.parse(new_bridge)

    test_cls = next(
        n for n in tt.body
        if isinstance(n, ast.ClassDef) and n.name == "ApprovalBridgeTests"
    )
    setup = next(n for n in test_cls.body if isinstance(n, ast.FunctionDef) and n.name == "setUp")

    # Update the exact fixture payload expression in setUp.
    setup_segment = ast.get_source_segment(ts, setup)
    old_payload = 'json.dumps({"task_id": self.task_id, "plan_sha256": digest})'
    new_payload = 'json.dumps({"task_id": self.task_id, "plan_sha256": digest, "category": self.category})'
    if old_payload not in setup_segment:
        raise RuntimeError("Exact approval fixture payload not found; refusing modification.")
    setup_segment = setup_segment.replace(old_payload, new_payload, 1)

    tlines = ts.splitlines(keepends=True)
    new_tests = "".join(
        tlines[:setup.lineno - 1]
        + [line + "\n" for line in setup_segment.splitlines()]
        + tlines[setup.end_lineno:]
    )
    tt2 = ast.parse(new_tests)
    test_cls2 = next(n for n in tt2.body if isinstance(n, ast.ClassDef) and n.name == "ApprovalBridgeTests")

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
            "UPDATE tasks SET detail=?, category=? WHERE id=?",
            (detail, "file_change", self.task_id)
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
        payload = {
            "task_id": self.task_id,
            "plan_sha256": hashlib.sha256(detail.encode()).hexdigest(),
            "protected_change_approval_id": "protected-1",
            "staged_payload_sha256": hashlib.sha256(staged.encode()).hexdigest()
        }
        con.execute(
            "INSERT INTO approvals VALUES (?,?,?,?)",
            (
                self.approval_id,
                "file_change_execution_authorization",
                "approved_for_file_change_execution",
                json.dumps(payload)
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
        con.execute("UPDATE approvals SET payload='{}' WHERE id='protected-1'")
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

    def test_rejects_approval_payload_category_mismatch(self):
        con = sqlite3.connect(self.db)
        payload = json.dumps({
            "task_id": self.task_id,
            "plan_sha256": hashlib.sha256(self.detail.encode()).hexdigest(),
            "category": "project_analysis"
        })
        con.execute("UPDATE approvals SET payload=? WHERE id=?", (payload, self.approval_id))
        con.commit()
        con.close()
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()
'''
    # Insert inside the test class, immediately after its final method.
    class_end = test_cls2.end_lineno
    lines2 = new_tests.splitlines(keepends=True)
    new_tests = "".join(
        lines2[:class_end] + [line + "\n" for line in extra.strip("\n").splitlines()]
        + lines2[class_end:]
    )
    ast.parse(new_tests)

    atomic(bridge, bom(b0) + new_bridge.encode("utf-8"))
    atomic(tests, bom(t0) + new_tests.encode("utf-8"))

    for label, pattern in (
        ("TARGETED", "test_agent_approval_bridge.py"),
        ("FULL", "test_*.py"),
    ):
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", pattern],
            cwd=root, capture_output=True, text=True, errors="replace"
        )
        log = result.stdout + "\n" + result.stderr
        (report / f"{label.lower()}_tests.log").write_text(log, encoding="utf-8")
        print(label + "_EXIT=" + str(result.returncode))
        for line in log.splitlines():
            if line.startswith(("Ran ", "OK", "FAILED", "ERROR")):
                print(line)
        if result.returncode:
            raise RuntimeError(label + " tests failed.")

    print("TARGETED_TESTS=PASS")
    print("FULL_REGRESSION=PASS")
    print("BRIDGE_SHA256=" + hashlib.sha256(bridge.read_bytes()).hexdigest())
    print("TEST_SHA256=" + hashlib.sha256(tests.read_bytes()).hexdigest())

except Exception as exc:
    restore()
    print("ROLLBACK=RESTORED")
    print("FAILURE=" + str(exc))
    sys.exit(1)
