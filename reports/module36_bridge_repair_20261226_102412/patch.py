import ast, pathlib, sys

path = pathlib.Path(sys.argv[1])
src = path.read_text(encoding="utf-8-sig")
tree = ast.parse(src)

cls = next(
    n for n in tree.body
    if isinstance(n, ast.ClassDef) and n.name == "AgentApprovalBridge"
)
method = next(
    n for n in cls.body
    if isinstance(n, ast.FunctionDef) and n.name == "validate"
)

replacement = '''    def validate(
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

        if not isinstance(approval_id, str) or not approval_id.strip():
            raise AgentApprovalBridgeError("Approval reference is required.")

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

                if not isinstance(protected_id, str) or not protected_id:
                    raise AgentApprovalBridgeError("Protected approval reference is missing.")

                if not isinstance(staged_hash, str) or not staged_hash:
                    raise AgentApprovalBridgeError("Staged payload hash is missing.")

                protected = con.execute(
                    "SELECT * FROM approvals WHERE id = ?",
                    (protected_id,),
                ).fetchone()

                if protected is None:
                    raise AgentApprovalBridgeError("Protected approval not found.")

                if (
                    self._row_value(protected, "action") != "protected_file_change"
                    or self._row_value(protected, "status") != "pending"
                ):
                    raise AgentApprovalBridgeError("Protected approval is not pending.")

                protected_payload = self._row_value(protected, "payload")
                if not isinstance(protected_payload, str):
                    raise AgentApprovalBridgeError("Protected payload is unavailable.")

                actual_staged_hash = hashlib.sha256(
                    protected_payload.encode("utf-8")
                ).hexdigest()

                if actual_staged_hash != staged_hash:
                    raise AgentApprovalBridgeError("Staged protected change has changed.")

            return True

        except sqlite3.Error as exc:
            raise AgentApprovalBridgeError(
                "Approval database validation failed."
            ) from exc
        finally:
            con.close()
'''

lines = src.splitlines(keepends=True)
start = method.lineno - 1
end = method.end_lineno
new_src = "".join(lines[:start]) + replacement + "\n" + "".join(lines[end:])

ast.parse(new_src)
path.write_text(new_src, encoding="utf-8-sig" if path.read_bytes().startswith(b"\xef\xbb\xbf") else "utf-8")
print("PATCH=APPLIED")
