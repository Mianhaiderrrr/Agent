import unittest

from app.agent_policy import (
    AgentPolicyError,
    MAX_PAYLOAD_NESTING,
    validate_result_payload,
    validate_task_payload,
)


class AgentPayloadValidationTests(unittest.TestCase):
    def test_accepts_normal_nested_json(self):
        payload = {"steps": [{"name": "inspect", "metadata": {"safe": True}}]}
        self.assertIs(validate_task_payload(payload), payload)

    def test_rejects_nesting_beyond_limit_without_recursion_error(self):
        payload = {"leaf": "value"}
        for _ in range(MAX_PAYLOAD_NESTING + 1):
            payload = {"nested": payload}
        with self.assertRaisesRegex(AgentPolicyError, "nesting limit"):
            validate_task_payload(payload)

    def test_accepts_nesting_at_limit(self):
        payload = {"leaf": "value"}
        for _ in range(MAX_PAYLOAD_NESTING):
            payload = {"nested": payload}
        self.assertIs(validate_task_payload(payload), payload)

    def test_rejects_excessive_container_count(self):
        payload = {"items": [{} for _ in range(10_001)]}
        with self.assertRaisesRegex(AgentPolicyError, "too many nested values"):
            validate_task_payload(payload)

    def test_rejects_non_string_nested_dictionary_keys(self):
        with self.assertRaisesRegex(AgentPolicyError, "keys must be strings"):
            validate_task_payload({"nested": {1: "invalid"}})

    def test_result_payload_uses_same_structural_limits(self):
        payload = {"result": []}
        for _ in range(MAX_PAYLOAD_NESTING + 1):
            payload = {"nested": payload}
        with self.assertRaises(AgentPolicyError):
            validate_result_payload(payload)


if __name__ == "__main__":
    unittest.main()
