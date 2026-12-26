from pathlib import Path
import ast
import re

path = Path(r"C:\\CreatorStudioAI\\agent\\reports\\stage16r_20261225_191418\\test_stage16r.py")
original = path.read_text(encoding="utf-8-sig")

replacements = {
"test_permission_engine_rejects_unknown_and_high_risk_categories": '''    def test_permission_engine_rejects_unknown_and_high_risk_categories(self):
        source, tree = parse("app/permission_engine.py")
        classify = functions(tree, "classify_action")
        self.assertEqual(len(classify), 1)
        segment = ast.get_source_segment(source, classify[0])
        self.assertIn("POLICIES", segment)
        self.assertIn("PermissionDenied", segment)

        policies = next(
            node.value for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "POLICIES"
                    for t in node.targets)
        )
        policy_map = ast.literal_eval(policies)
        self.assertEqual(
            set(policy_map),
            {"read", "local_write", "protected_write", "external", "system"}
        )
        self.assertTrue(policy_map["read"]["allowed"])
        self.assertTrue(policy_map["local_write"]["allowed"])
        self.assertTrue(policy_map["protected_write"]["allowed"])
        self.assertFalse(policy_map["external"]["allowed"])
        self.assertFalse(policy_map["system"]["allowed"])
''',
"test_existing_approval_bridge_checks_identity_and_payload": '''    def test_existing_approval_bridge_checks_identity_and_payload(self):
        source, tree = parse("app/permission_engine.py")
        bridge = functions(tree, "authorize_existing_approval")
        self.assertEqual(len(bridge), 1)
        segment = ast.get_source_segment(source, bridge[0])

        for contract in (
            "expected_action", "expected_status", "expected_payload",
            "approval_id", "details", "SELECT id, action, status, payload",
            "json.loads", "row[\\"action\\"]", "row[\\"status\\"]",
            "payload.get", "_audit", "PermissionDenied"
        ):
            self.assertIn(contract, segment)

        self.assertNotIn("consumed", segment)
''',
"test_protected_writer_has_single_authoritative_entrypoint": '''    def test_protected_writer_has_single_authoritative_entrypoint(self):
        source, tree = parse("app/protected_change_service.py")
        writers = functions(tree, "execute_approved_change")
        self.assertEqual(len(writers), 1)
        self.assertTrue(source.strip())

        file_source, file_tree = parse("app/file_change_executor.py")
        executor = functions(file_tree, "execute_file_change")
        self.assertEqual(len(executor), 1)
        segment = ast.get_source_segment(file_source, executor[0])

        imports = [
            node for node in file_tree.body
            if isinstance(node, ast.ImportFrom)
            and node.module == "app.protected_change_service"
        ]
        self.assertTrue(any(
            alias.name == "execute_approved_change"
            for node in imports for alias in node.names
        ))
        self.assertIn("change_fn is None", segment)
        self.assertIn("change_fn = execute_approved_change", segment)
        self.assertTrue(calls(executor[0], "change_fn"))
'''
}

updated = original
for name, body in replacements.items():
    pattern = (
        r"(?ms)^    def " + re.escape(name) +
        r"\\(self\\):\\n.*?(?=^    def |^if __name__|\\Z)"
    )
    updated, count = re.subn(pattern, body + "\\n", updated, count=1)
    if count != 1:
        raise RuntimeError(f"Could not uniquely replace {name}; count={count}")

ast.parse(updated)
temp = path.with_suffix(".py.stage16r.tmp")
temp.write_text(updated, encoding="utf-8")
temp.replace(path)
print("PASS: STAGE16R_AUDIT_ASSERTIONS_CORRECTED")