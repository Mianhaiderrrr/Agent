from pathlib import Path
import hashlib
import json
import sys

root = Path(r"C:\CreatorStudioAI\agent")
bridge_path = root / "app/agent_approval_bridge.py"
tests_path = root / "tests/test_agent_approval_bridge.py"

bridge = bridge_path.read_text(encoding="utf-8-sig")
tests = tests_path.read_text(encoding="utf-8-sig")

old = '''            validate_approval_actor(agent_id, approver_id)
            validate_approval_reference(approval_id, approval_id)
'''
new = '''            validate_approval_actor(agent_id, approver_id)
'''
if bridge.count(old) != 1:
    raise RuntimeError("Could not uniquely locate approval identity validation.")
bridge = bridge.replace(old, new, 1)

old = '''            task_category = self._row_value(task, "category")
            if task_category != category:
                raise AgentApprovalBridgeError("Legacy task category mismatch.")

            return True
'''
new = '''            try:
                plan = json.loads(detail)
            except (TypeError, ValueError):
                raise AgentApprovalBridgeError("Legacy task plan is invalid.") from None

            if not isinstance(plan, dict):
                raise AgentApprovalBridgeError("Legacy task plan is invalid.")

            if plan.get("category") != category:
                raise AgentApprovalBridgeError("Legacy task category mismatch.")

            return True
'''
if bridge.count(old) != 1:
    raise RuntimeError("Could not uniquely locate legacy category validation.")
bridge = bridge.replace(old, new, 1)

old = '''        self.detail = '{"plan":"read-only"}'
'''
new = '''        self.detail = json.dumps({
            "version": 1,
            "status": "planned",
            "category": "project_search",
            "title": "Read-only project search",
            "request": "Search the local project",
            "steps": ["Search indexed project content"],
            "requires_user_approval": True,
            "execution": {
                "performed": False,
                "commands_executed": False,
                "files_modified": False
            }
        }, separators=(",", ":"))
'''
if tests.count(old) != 1:
    raise RuntimeError("Could not uniquely locate test plan fixture.")
tests = tests.replace(old, new, 1)

# Add a negative test proving category is derived from the approved plan.
anchor = '''    def test_rejects_wrong_category(self):
        with self.assertRaises(AgentApprovalBridgeError):
            self.validate(category="testing")

'''
addition = anchor + '''    def test_rejects_plan_category_mismatch(self):
        con = sqlite3.connect(self.db)
        altered = self.detail.replace(
            '"category":"project_search"',
            '"category":"project_analysis"'
        )
        digest = hashlib.sha256(altered.encode("utf-8")).hexdigest()
        con.execute(
            "UPDATE tasks SET detail=? WHERE id=?",
            (altered, self.task_id)
        )
        con.execute(
            "UPDATE approvals SET payload=? WHERE id=?",
            (json.dumps({
                "task_id": self.task_id,
                "plan_sha256": digest
            }), self.approval_id)
        )
        con.commit()
        con.close()

        with self.assertRaises(AgentApprovalBridgeError):
            self.validate()

'''
if tests.count(anchor) != 1:
    raise RuntimeError("Could not locate category test insertion point.")
tests = tests.replace(anchor, addition, 1)

# Atomic replacement; originals are separately backed up.
for path, content in ((bridge_path, bridge), (tests_path, tests)):
    temp = path.with_suffix(path.suffix + ".module41.tmp")
    temp.write_text(content, encoding="utf-8-sig" if path == bridge_path else "utf-8")
    temp.replace(path)

print("PATCH=APPLIED")
