from pathlib import Path
import re

p = Path(r"C:\CreatorStudioAI\agent\reports\stage17n_20261225_203924\stage17n_audit.py")
text = p.read_text(encoding="utf-8-sig")

pattern = r"(?ms)^    def test_security_middleware_and_auth_entrypoints\(self\):.*?(?=^if __name__|^    def |\Z)"
replacement = '''    def test_security_middleware_and_auth_entrypoints(self):
        auth_text, auth = functions("app/local_auth.py")
        security_text, security = functions("app/local_security.py")

        self.assertTrue({"init_auth", "create_session", "revoke_session"}.issubset(auth))
        self.assertIn("LocalAuthenticationMiddleware", auth_text)
        self.assertIn("LocalBrowserSecurityMiddleware", security_text)

        self.assertIn("verify_session", auth)
        self.assertIn("cookie_token", auth)
'''

updated, count = re.subn(pattern, replacement, text, count=1)
if count != 1:
    raise RuntimeError("Expected audit method not found; no changes written.")

compile(updated, str(p), "exec")
tmp = p.with_suffix(".tmp")
tmp.write_text(updated, encoding="utf-8")
tmp.replace(p)
print("PASS: SECURITY_AUDIT_ASSERTION_CORRECTED")
