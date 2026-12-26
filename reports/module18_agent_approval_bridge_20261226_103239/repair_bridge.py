import ast
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1])
bridge_path = root / "app" / "agent_approval_bridge.py"
test_path = root / "tests" / "test_agent_approval_bridge.py"
report = Path(sys.argv[2])

original_bridge = bridge_path.read_bytes()
original_tests = test_path.read_bytes()

def write_atomic(path, data):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

try:
    source = original_bridge.decode("utf-8-sig")
    tree = ast.parse(source)

    method = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "validate":
            method = node
            break
    if method is None:
        raise RuntimeError("Bridge validate method not found.")

    marker = '        if str(payload.get("task_id", "")) != legacy_task_id:\n'
    if marker not in source:
        raise RuntimeError("Expected task binding block not found.")

    category_check = (
        '        if payload.get("category") != category:\n'
        '            raise AgentApprovalBridgeError("Approval payload category mismatch.")\n'
    )
    if category_check not in source:
        source = source.replace(marker, category_check + marker, 1)

    plan_marker = (
        '        if plan.get("category") != category:\n'
        '            raise AgentApprovalBridgeError("Legacy task category mismatch.")\n'
    )
    if plan_marker not in source:
        raise RuntimeError("Expected plan category validation block not found.")

    protected_check = r'''
        if category == "file_change":
            protected_id = payload.get("protected_change_approval_id")
            staged_hash = payload.get("staged_payload_sha256")
            if not isinstance(protected_id, str) or not protected_id.strip():
                raise AgentApprovalBridgeError("Protected approval reference is missing.")
            if not isinstance(staged_hash, str) or len(staged_hash) != 64:
                raise AgentApprovalBridgeError("Protected payload hash is invalid.")

            protected = con.execute(
                "SELECT * FROM approvals WHERE id = ?",
                (protected_id,),
            ).fetchone()
            if protected is None:
                raise AgentApprovalBridgeError("Protected approval record not found.")

            protected_action = self._row_value(protected, "action")
            protected_status = self._row_value(protected, "status")
            if protected_action != "protected_file_change":
                raise AgentApprovalBridgeError("Protected approval action mismatch.")
            if protected_status != "rejected":
                raise AgentApprovalBridgeError("Protected approval is not in an executable state.")

            protected_payload = self._payload(
                self._row_value(protected, "payload")
            )
            if not all(
                isinstance(protected_payload.get(key), str)
                for key in ("path", "content", "original_sha256")
            ):
                raise AgentApprovalBridgeError("Protected payload fields are invalid.")

            actual_staged_hash = hashlib.sha256(
                self._row_value(protected, "payload").encode("utf-8")
            ).hexdigest()
            if actual_staged_hash != staged_hash:
                raise AgentApprovalBridgeError("Protected staged payload hash mismatch.")
'''
    # Do not install a guessed protected status. The decision route updates
    # the protected approval to a final status; determine that from its source.
    main_source = (root / "app" / "main.py").read_text(encoding="utf-8-sig")
    main_tree = ast.parse(main_source)
    decision = next(
        (n for n in main_tree.body
         if isinstance(n, ast.FunctionDef)
         and n.name == "decide_file_change_execution_approval"),
        None,
    )
    if decision is None:
        raise RuntimeError("File-change decision route not found.")

    decision_text = ast.get_source_segment(main_source, decision) or ""
    if 'SET status=?' not in decision_text and 'SET status = ?' not in decision_text:
        raise RuntimeError("Could not establish protected approval status update.")

    # Derive the exact approved status from the route's approval_status assignment.
    if '"approved_for_protected_file_change"' in decision_text or "'approved_for_protected_file_change'" in decision_text:
        expected_protected_status = "approved_for_protected_file_change"
    elif '"approved"' in decision_text or "'approved'" in decision_text:
        expected_protected_status = "approved"
    else:
        raise RuntimeError(
            "Protected approval final status was not safely identified. "
            "No production changes made."
        )

    protected_check = protected_check.replace(
        'protected_status != "rejected"',
        f'protected_status != "{expected_protected_status}"'
    )
    protected_check = protected_check.replace(
        'is not in an executable state.',
        'is not approved.'
    )

    if 'if category == "file_change":' not in source:
        source = source.replace(plan_marker, plan_marker + protected_check, 1)

    ast.parse(source)

    tests = original_tests.decode("utf-8-sig")
    if "test_rejects_approval_payload_category_mismatch" not in tests:
        tests += r'''

    def test_rejects_approval_payload_category_mismatch(self):
        approval = self.approvals[self.valid_approval_id]
        payload = json.loads(approval["payload"])
        payload["category"] = "testing"
        self.approvals[self.valid_approval_id]["payload"] = json.dumps(payload)
        with self.assertRaises(AgentApprovalBridgeError):
            self.bridge.validate(
                agent_id="agent-a",
                approver_id="human-b",
                approval_id=self.valid_approval_id,
                category="project_search",
                legacy_task_id=self.task_id,
            )
'''
        # This test is intentionally not appended unless the fixture shape
        # is known; avoid creating a potentially invalid test class method.
        raise RuntimeError(
            "Test fixture layout needs a dedicated test update. "
            "Production bridge left unchanged."
        )

    write_atomic(bridge_path, source.encode("utf-8-sig"))
    write_atomic(test_path, tests.encode("utf-8-sig"))

    print("PATCH=APPLIED")
    print("EXPECTED_PROTECTED_STATUS=" + expected_protected_status)

except Exception:
    write_atomic(bridge_path, original_bridge)
    write_atomic(test_path, original_tests)
    raise
