from pathlib import Path

p = Path(r"C:\CreatorStudioAI\agent\reports\stage17d_retry_20261225_194906\test_stage17d.py")
s = p.read_text(encoding="utf-8-sig")

old = '''    def test_protected_change_checks_approval_before_write(self):
        src = self.read("app/protected_change_service.py")
        auth = src.find("authorize")
        write = src.find("write")
        self.assertGreaterEqual(auth, 0)
        self.assertGreaterEqual(write, 0)
        self.assertLess(auth, write)
'''

new = '''    def test_protected_change_checks_approval_before_write(self):
        main = self.read("app/main.py")
        engine = self.read("app/permission_engine.py")
        service = self.read("app/protected_change_service.py")

        start = main.find("def decide_protected_change(")
        self.assertGreaterEqual(start, 0)
        end = main.find("@app.post", start + 1)
        route = main[start:end if end >= 0 else None]

        auth = route.find("authorize_existing_approval(")
        consume = route.find('"executing"')
        dispatch = route.find("execute_approved_change(payload)")

        self.assertGreaterEqual(auth, 0)
        self.assertGreaterEqual(consume, 0)
        self.assertGreaterEqual(dispatch, 0)
        self.assertLess(auth, consume)
        self.assertLess(consume, dispatch)

        self.assertIn("protected_file_change", route)
        self.assertIn("protected_write", route)
        self.assertIn('"pending"', route)
        self.assertIn("def authorize_existing_approval(", engine)
        self.assertIn("permission_audit", engine)
        self.assertIn("def execute_approved_change(", service)
        self.assertIn("original_sha256", service)
        self.assertIn("current_hash", service)
'''

if s.count(old) != 1:
    raise SystemExit(f"Expected exactly one stale test block; found {s.count(old)}. No changes made.")

p.write_text(s.replace(old, new, 1), encoding="utf-8")
print("PASS: STAGE17D_AUDIT_PATCHED")
