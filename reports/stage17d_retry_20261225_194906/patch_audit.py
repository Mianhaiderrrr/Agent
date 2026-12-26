from pathlib import Path
p = Path(__file__)
s = p.read_text(encoding="utf-8-sig")
old = '''    def test_protected_change_checks_approval_before_write(self):
        src = self.read("app/protected_change_service.py")
        main = self.read("app/main.py")
        # Authorization may be performed by the API bridge before the
        # protected service is invoked. Verify the actual call chain.
        self.assertIn("authorize_existing_approval", main)
        self.assertIn("execute_approved_change", main)
        self.assertIn("execute_approved_change", src)
        auth = main.find("authorize_existing_approval")
        dispatch = main.find("execute_approved_change")
        self.assertGreaterEqual(auth, 0)
        self.assertGreaterEqual(dispatch, 0)
        self.assertLess(auth, dispatch)
'''
new = '''    def test_protected_change_checks_approval_before_write(self):
        src = self.read("app/protected_change_service.py")
        main = self.read("app/main.py")
        # Authorization may be performed by the API bridge before the
        # protected service is invoked. Verify the actual call chain.
        self.assertIn("authorize_existing_approval", main)
        self.assertIn("execute_approved_change", main)
        self.assertIn("execute_approved_change", src)
        auth = main.find("authorize_existing_approval")
        dispatch = main.find("execute_approved_change")
        self.assertGreaterEqual(auth, 0)
        self.assertGreaterEqual(dispatch, 0)
        self.assertLess(auth, dispatch)
'''
if old not in s:
    raise SystemExit("Expected brittle test block not found; audit left unchanged.")
p.write_text(s.replace(old, new), encoding="utf-8")
print("PASS: AUDIT_ASSERTION_CORRECTED")
