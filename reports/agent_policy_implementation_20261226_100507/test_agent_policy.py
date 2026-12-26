import sys
import unittest
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))

from app.agent_policy import (
    AgentPolicyError,
    classify_agent_task,
    validate_category,
    validate_task_payload,
    validate_result_payload,
    validate_approval_actor,
    validate_approval_reference,
)

class AgentPolicyTests(unittest.TestCase):
    def test_read_categories(self):
        for category in ("project_search", "project_analysis"):
            result = classify_agent_task(category)
            self.assertTrue(result["allowed"])
            self.assertFalse(result["approval_required"])
            self.assertEqual(result["permission_category"], "read")

    def test_testing_requires_approval(self):
        result = classify_agent_task("testing")
        self.assertTrue(result["allowed"])
        self.assertTrue(result["approval_required"])
        self.assertEqual(result["permission_category"], "local_write")

    def test_file_change_requires_protected_approval(self):
        result = classify_agent_task("file_change")
        self.assertTrue(result["allowed"])
        self.assertTrue(result["approval_required"])
        self.assertEqual(result["permission_category"], "protected_write")

    def test_development_is_blocked(self):
        with self.assertRaises(AgentPolicyError):
            classify_agent_task("development")

    def test_general_is_blocked(self):
        with self.assertRaises(AgentPolicyError):
            classify_agent_task("general")

    def test_unknown_category_is_rejected(self):
        with self.assertRaises(AgentPolicyError):
            classify_agent_task("unknown")

    def test_category_validation(self):
        self.assertEqual(validate_category("testing"), "testing")
        with self.assertRaises(AgentPolicyError):
            validate_category("shell")

    def test_payload_accepts_valid_dictionary(self):
        payload = {"task": "inspect project", "options": {"safe": True}}
        self.assertEqual(validate_task_payload(payload), payload)

    def test_payload_rejects_non_dictionary(self):
        with self.assertRaises(AgentPolicyError):
            validate_task_payload(["not", "a", "dictionary"])

    def test_payload_rejects_oversized_data(self):
        with self.assertRaises(AgentPolicyError):
            validate_task_payload({"data": "x" * 70000})

    def test_payload_rejects_non_json_values(self):
        with self.assertRaises(AgentPolicyError):
            validate_task_payload({"invalid": object()})

    def test_payload_rejects_non_string_keys(self):
        with self.assertRaises(AgentPolicyError):
            validate_task_payload({1: "invalid key"})

    def test_result_size_is_limited(self):
        with self.assertRaises(AgentPolicyError):
            validate_result_payload({"data": "x" * 300000})

    def test_result_accepts_small_dictionary(self):
        self.assertEqual(validate_result_payload({"ok": True}), {"ok": True})

    def test_agent_cannot_approve_own_task(self):
        with self.assertRaises(AgentPolicyError):
            validate_approval_actor("agent-1", "agent-1")

    def test_distinct_approver_is_allowed(self):
        self.assertTrue(validate_approval_actor("agent-1", "user-1"))

    def test_identity_comparison_is_case_insensitive(self):
        with self.assertRaises(AgentPolicyError):
            validate_approval_actor("Agent-1", "agent-1")

    def test_approval_reference_must_match(self):
        self.assertTrue(validate_approval_reference("approval-1", "approval-1"))
        with self.assertRaises(AgentPolicyError):
            validate_approval_reference("approval-1", "approval-2")

    def test_missing_approval_reference_is_rejected(self):
        with self.assertRaises(AgentPolicyError):
            validate_approval_reference("", "approval-1")

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(AgentPolicyTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"AGENT_POLICY_TESTS={result.testsRun}")
    print(f"AGENT_POLICY_FAILURES={len(result.failures) + len(result.errors)}")
    raise SystemExit(0 if result.wasSuccessful() else 1)