from pathlib import Path

p = Path(r"C:\CreatorStudioAI\agent\reports\stage17e_20261225_195748\test_stage17e.py")
s = p.read_text(encoding="utf-8-sig")

old1 = '''        for token in (
            "expected_action",
            "expected_status",
            "expected_payload",
            "approval_id",
            "permission_audit",
        ):
'''

new1 = '''        for token in (
            "expected_action",
            "expected_status",
            "expected_payload",
            "approval_id",
            "_audit",
        ):
'''

old2 = '''        audit = body.find("_audit(")
        denial = body.find("raise PermissionDenied")
        self.assertGreaterEqual(audit, 0)
        self.assertGreaterEqual(denial, 0)
        self.assertLess(audit, denial)
'''

new2 = '''        audit = body.find("_audit(")
        denial_guard = body.find("if not valid:")
        denial = body.find("raise PermissionDenied", denial_guard)
        self.assertGreaterEqual(audit, 0)
        self.assertGreaterEqual(denial_guard, 0)
        self.assertGreaterEqual(denial, 0)
        self.assertLess(audit, denial_guard)
        self.assertLess(denial_guard, denial)
'''

if s.count(old1) != 1:
    raise SystemExit(f"Expected one stale identity assertion; found {s.count(old1)}")
if s.count(old2) != 1:
    raise SystemExit(f"Expected one stale audit-order assertion; found {s.count(old2)}")

s = s.replace(old1, new1, 1).replace(old2, new2, 1)
p.write_text(s, encoding="utf-8")
print("PASS: STAGE17E_AUDIT_ASSERTIONS_CORRECTED")
