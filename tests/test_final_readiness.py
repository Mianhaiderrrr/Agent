from __future__ import annotations

import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")

class FinalReadinessContractTests(unittest.TestCase):
    def test_runtime_configuration_uses_only_the_local_llm(self):
        config = json.loads(source("config/settings.json"))
        self.assertEqual(config.get("host"), "127.0.0.1")
        self.assertEqual(config.get("port"), 8765)
        self.assertIs(config.get("llm_enabled"), True)
        self.assertEqual(config.get("llm_base_url"), "http://127.0.0.1:11434")
        self.assertEqual(config.get("llm_model"), "qwen2.5:3b")
        self.assertEqual(config.get("project_root"), r"C:\CreatorStudioAI")

    def test_launcher_binds_only_to_loopback(self):
        launcher = source("start.ps1")
        self.assertIn('"127.0.0.1"', launcher)
        self.assertIn('"--host","127.0.0.1"', launcher)
        self.assertNotIn('"0.0.0.0"', launcher)

    def test_main_installs_authentication_and_browser_guards(self):
        main = source("app/main.py")
        self.assertIn("app.add_middleware(LocalAuthenticationMiddleware", main)
        self.assertIn("app.add_middleware(LocalBrowserSecurityMiddleware)", main)
        self.assertIn("verify_session(DB_PATH, token)", main)

    def test_authentication_public_allowlist_is_minimal(self):
        auth = source("app/local_auth.py")
        self.assertIn("hashlib.pbkdf2_hmac", auth)
        self.assertIn("ITERATIONS = 310_000", auth)
        self.assertIn("hashlib.sha256(token.encode", auth)
        self.assertIn("hmac.compare_digest", auth)
        public = re.search(r"PUBLIC\s*=\s*\{([^}]+)\}", auth, re.S)
        self.assertIsNotNone(public)
        paths = set(re.findall(r'"(/api/[^"]+)"', public.group(1)))
        self.assertEqual(paths, {"/api/auth/status", "/api/auth/setup", "/api/auth/login"})

    def test_browser_guard_enforces_loopback_origin_and_mutation_header(self):
        security = source("app/local_security.py")
        self.assertIn("ipaddress.ip_address(host).is_loopback", security)
        self.assertIn('parsed.scheme != "http"', security)
        self.assertIn('headers.get("x-jarvis-request") != "1"', security)
        self.assertIn("status_code=403", security)

    def test_permission_policy_fails_closed_for_external_and_system_actions(self):
        policy = source("app/permission_engine.py")
        self.assertRegex(policy, r'"external":\s*\{"approval":\s*True,\s*"allowed":\s*False\}')
        self.assertRegex(policy, r'"system":\s*\{"approval":\s*True,\s*"allowed":\s*False\}')
        self.assertIn("BEGIN IMMEDIATE", policy)
        self.assertIn("SET consumed = 1", policy)
        self.assertIn("consumed = 0 AND expires_at > ?", policy)

    def test_protected_changes_are_scoped_and_hash_guarded(self):
        protected = source("app/protected_change_service.py")
        self.assertIn("MAX_CONTENT_BYTES = 300 * 1024", protected)
        self.assertIn("candidate.is_absolute()", protected)
        self.assertIn("target.relative_to(root)", protected)
        self.assertIn('target.suffix.lower() != ".py"', protected)
        self.assertIn('relative.lower().startswith("tests/")', protected)
        self.assertIn("current_hash.lower() != expected_hash.lower()", protected)
        self.assertIn("_run_regressions(", protected)

    def test_agent_management_does_not_enable_background_execution(self):
        management = source("app/agent_management_api.py")
        self.assertIn('"automatic_recovery": False', management)
        self.assertIn('scheduler is not None', management)
        self.assertIn('scheduler.run_once', management)
        self.assertNotIn('run_forever(', management)
        self.assertIn("owner_resolver", management)
        self.assertIn("Depends(require_owner)", management)

    def test_project_workflows_expose_only_supported_categories(self):
        workflows = source("app/project_workflow.py")
        tree = ast.parse(workflows)
        assignment = next(
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "EXECUTION_WORKFLOWS"
                for target in node.targets
            )
        )
        found = set(ast.literal_eval(assignment.value))
        self.assertEqual(found, {"project_search", "project_analysis", "testing", "file_change"})
        self.assertIn("protected_change_setup", workflows)
        self.assertIn("awaiting_execution_approval", workflows)

    def test_documentation_preserves_local_first_safety_claims(self):
        readme = source("README.md")
        self.assertIn("127.0.0.1", readme)
        self.assertIn("no arbitrary PowerShell/CMD endpoint", readme)
        self.assertIn("does not install", readme)
        self.assertIn("does not send", readme)
        self.assertIn("Conversation history is stored", readme)
        self.assertIn("explicit manual queue-runner action", readme)
        self.assertIn("No hidden background scheduler", readme)

    def test_no_arbitrary_shell_execution_route_is_registered(self):
        main = source("app/main.py")
        route_paths = re.findall(r"@app\.(?:get|post|put|patch|delete)\(\s*['\"]([^'\"]+)", main)
        forbidden = [path for path in route_paths if re.search(r"(?:shell|powershell|cmd|execute-command)", path, re.I)]
        self.assertEqual(forbidden, [])

if __name__ == "__main__":
    unittest.main()
