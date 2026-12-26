from pathlib import Path
import ast, re

p = Path(r"C:\\CreatorStudioAI\\agent\\reports\\stage16r_20261225_191418\\test_stage16r.py")
s = p.read_text(encoding="utf-8-sig")

methods = {
"test_permission_engine_rejects_unknown_and_high_risk_categories": """    def test_permission_engine_rejects_unknown_and_high_risk_categories(self):
        source, tree = parse("app/permission_engine.py")
        matches = functions(tree, "classify_action")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0])
        self.assertIn("POLICIES", segment)
        self.assertIn("PermissionDenied", segment)
        policy_node = next(
            n.value for n in tree.body
            if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "POLICIES" for t in n.targets)
        )
        policies = ast.literal_eval(policy_node)
        self.assertEqual(set(policies), {"read", "local_write", "protected_write", "external", "system"})
        self.assertTrue(policies["read"]["allowed"])
        self.assertTrue(policies["local_write"]["allowed"])
        self.assertTrue(policies["protected_write"]["allowed"])
        self.assertFalse(policies["external"]["allowed"])
        self.assertFalse(policies["system"]["allowed"])
""",
"test_existing_approval_bridge_checks_identity_and_payload": """    def test_existing_approval_bridge_checks_identity_and_payload(self):
        source, tree = parse("app/permission_engine.py")
        matches = functions(tree, "authorize_existing_approval")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0])
        for contract in (
            "expected_action", "expected_status", "expected_payload",
            "approval_id", "details", "SELECT id, action, status, payload",
            "json.loads", 'row["action"]', 'row["status"]',
            "payload.get", "_audit", "PermissionDenied"
        ):
            self.assertIn(contract, segment)
        self.assertNotIn("consumed", segment)
""",
"test_protected_writer_has_single_authoritative_entrypoint": """    def test_protected_writer_has_single_authoritative_entrypoint(self):
        source, tree = parse("app/protected_change_service.py")
        writers = functions(tree, "execute_approved_change")
        self.assertEqual(len(writers), 1)
        self.assertTrue(source.strip())

        file_source, file_tree = parse("app/file_change_executor.py")
        executor = functions(file_tree, "execute_file_change")
        self.assertEqual(len(executor), 1)
        segment = ast.get_source_segment(file_source, executor[0])
        imports = [
            n for n in file_tree.body
            if isinstance(n, ast.ImportFrom)
            and n.module == "app.protected_change_service"
        ]
        self.assertTrue(any(
            a.name == "execute_approved_change"
            for n in imports for a in n.names
        ))
        self.assertIn("change_fn is None", segment)
        self.assertIn("change_fn = execute_approved_change", segment)
        self.assertTrue(calls(executor[0], "change_fn"))
"""
}

for name, body in methods.items():
    pattern = r"(?ms)^    def " + re.escape(name) + r"\(self\):\n.*?(?=^    def |^if __name__|\Z)"
    s, count = re.subn(pattern, lambda _: body + "\n", s, count=1)
    if count != 1:
        raise RuntimeError(f"Expected one method to replace: {name}; found {count}")

ast.parse(s)
tmp = p.with_suffix(".stage16r.tmp")
tmp.write_text(s, encoding="utf-8")
tmp.replace(p)
print("PASS: AUDIT_ASSERTIONS_UPDATED")