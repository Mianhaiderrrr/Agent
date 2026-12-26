import json
import unittest

from app.task_governance import (
    GovernanceError,
    validate_plan_detail,
    task_status_after_decision,
)


def sample_plan(category="project_search"):
    return {
        "version": 1,
        "status": "planned",
        "title": "Find module",
        "request": "Find the module",
        "category": category,
        "requires_user_approval": True,
        "requires_protected_change_approval": category == "file_change",
        "steps": ["Inspect project index."],
        "execution": {
            "performed": False,
            "commands_executed": False,
            "files_modified": False,
        },
    }


class GovernanceTests(unittest.TestCase):
    def test_valid_plan(self):
        result = validate_plan_detail(json.dumps(sample_plan()))
        self.assertEqual(result["category"], "project_search")

    def test_invalid_json(self):
        with self.assertRaises(GovernanceError):
            validate_plan_detail("{")

    def test_reject_non_object(self):
        with self.assertRaises(GovernanceError):
            validate_plan_detail("[]")

    def test_reject_unknown_category(self):
        plan = sample_plan()
        plan["category"] = "arbitrary_execution"
        with self.assertRaises(GovernanceError):
            validate_plan_detail(json.dumps(plan))

    def test_reject_missing_approval(self):
        plan = sample_plan()
        plan["requires_user_approval"] = False
        with self.assertRaises(GovernanceError):
            validate_plan_detail(json.dumps(plan))

    def test_reject_claimed_execution(self):
        plan = sample_plan()
        plan["execution"]["commands_executed"] = True
        with self.assertRaises(GovernanceError):
            validate_plan_detail(json.dumps(plan))

    def test_file_change_requires_protection(self):
        plan = sample_plan("file_change")
        plan["requires_protected_change_approval"] = False
        with self.assertRaises(GovernanceError):
            validate_plan_detail(json.dumps(plan))

    def test_reject_invalid_steps(self):
        plan = sample_plan()
        plan["steps"] = ["", 42]
        with self.assertRaises(GovernanceError):
            validate_plan_detail(json.dumps(plan))

    def test_approval_does_not_execute(self):
        self.assertEqual(
            task_status_after_decision("approve_for_manual_work"),
            "approved_not_executed",
        )

    def test_rejection(self):
        self.assertEqual(task_status_after_decision("reject"), "rejected")

    def test_unknown_decision(self):
        with self.assertRaises(GovernanceError):
            task_status_after_decision("execute_now")


if __name__ == "__main__":
    unittest.main()