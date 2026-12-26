import ast
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
DESIGN_PATH = Path(sys.argv[2]).resolve()
DESIGN = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))

class AgentPolicyContractTests(unittest.TestCase):
    def test_design_is_non_destructive(self):
        self.assertFalse(DESIGN["production_changes"])
        self.assertEqual(set(DESIGN["proposed_modules"]), {
            "app/agent_policy.py", "app/agent_orchestrator.py",
            "app/agent_events.py"
        })

    def test_source_hashes_still_match(self):
        for relative, expected in DESIGN["source_manifest"].items():
            path = ROOT / relative
            self.assertTrue(path.is_file(), relative)
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(),
                expected["sha256"], relative
            )

    def test_registry_allowlist_matches_live_source(self):
        source = (ROOT / "app/executor_registry.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        actual = None
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "ALLOWED_CATEGORIES"
                for t in node.targets
            ):
                value = node.value
                if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
                    value = value.args[0]
                actual = sorted(ast.literal_eval(value))
        self.assertEqual(actual, DESIGN["registry_categories"])

    def test_unimplemented_categories_are_blocked(self):
        policy = DESIGN["security_contract"]
        self.assertIn("development", policy["blocked_categories"])
        self.assertIn("general", policy["blocked_categories"])
        self.assertFalse(set(policy["blocked_categories"]) &
                         set(policy["read_categories"]) &
                         set(policy["approval_categories"]))

    def test_read_categories_are_explicit(self):
        self.assertEqual(set(DESIGN["security_contract"]["read_categories"]),
                         {"project_search", "project_analysis"})

    def test_approval_categories_are_explicit(self):
        self.assertEqual(set(DESIGN["security_contract"]["approval_categories"]),
                         {"testing", "file_change"})

    def test_protected_change_requires_all_approvals(self):
        required = set(DESIGN["security_contract"]["file_change_requires"])
        self.assertTrue({
            "manual_task_approval", "protected_file_change_approval",
            "file_change_execution_approval", "plan_hash_match",
            "staged_payload_hash_match"
        }.issubset(required))

    def test_agent_tasks_are_separate_from_legacy_tasks(self):
        self.assertTrue(DESIGN["security_contract"]["legacy_tasks_and_agent_tasks_are_distinct"])

    def test_claim_next_is_not_authorization(self):
        self.assertTrue(DESIGN["security_contract"]["never_use_claim_next_as_authorization"])

    def test_approval_never_executes(self):
        self.assertTrue(DESIGN["security_contract"]["never_execute_on_approval_decision"])

    def test_no_agent_self_approval(self):
        self.assertFalse(DESIGN["security_contract"]["agent_self_approval"])

    def test_no_arbitrary_shell_or_direct_file_writes(self):
        policy = DESIGN["security_contract"]
        self.assertFalse(policy["arbitrary_shell"])
        self.assertFalse(policy["direct_file_writes"])
        self.assertFalse(policy["remote_services"])

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(AgentPolicyContractTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"POLICY_CONTRACT_TESTS={result.testsRun}")
    print(f"POLICY_CONTRACT_FAILURES={len(result.failures) + len(result.errors)}")
    raise SystemExit(0 if result.wasSuccessful() else 1)