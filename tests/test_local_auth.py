import ast, asyncio, sqlite3, tempfile, time, unittest
from pathlib import Path
from app.local_auth import (
    init_auth, setup_account, create_session, verify_session,
    revoke_session, _token_hash, LocalAuthenticationMiddleware,
    LOGIN_MAX_FAILURES
)

ROOT = Path(__file__).resolve().parents[1]

class LocalAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "auth.sqlite3"
        self.key = Path(self.temp.name) / "setup.key"
        init_auth(self.db, self.key)
        self.setup_key = self.key.read_text().strip()
        self.password = "Valid-Test-Password-123!"

    def tearDown(self):
        self.temp.cleanup()

    def configure(self):
        setup_account(self.db, self.key, self.setup_key, self.password)

    def test_setup_one_time(self):
        self.configure()
        self.assertFalse(self.key.exists())
        with self.assertRaises(ValueError):
            setup_account(self.db, self.key, self.setup_key, self.password)

    def test_password_hash_only(self):
        self.configure()
        con = sqlite3.connect(self.db)
        try:
            salt, hashed = con.execute("SELECT salt,password_hash FROM auth_users").fetchone()
        finally:
            con.close()
        self.assertEqual(len(salt), 16)
        self.assertEqual(len(hashed), 32)
        self.assertNotEqual(hashed, self.password.encode())

    def test_session_expiry_and_revoke(self):
        self.configure()
        token = create_session(self.db, self.password, "client")
        self.assertTrue(verify_session(self.db, token))
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT token_hash FROM auth_sessions").fetchone()[0], _token_hash(token))
            con.execute("UPDATE auth_sessions SET expires_at=?", (time.time()-1,))
            con.commit()
        finally:
            con.close()
        self.assertFalse(verify_session(self.db, token))
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0], 0)
        finally:
            con.close()
        token = create_session(self.db, self.password, "client")
        revoke_session(self.db, token)
        self.assertFalse(verify_session(self.db, token))

    def test_rate_limit_and_window_reset(self):
        self.configure()
        for _ in range(LOGIN_MAX_FAILURES):
            with self.assertRaisesRegex(ValueError, "Invalid password"):
                create_session(self.db, "incorrect", "client")
        with self.assertRaisesRegex(ValueError, "Too many"):
            create_session(self.db, self.password, "client")
        con = sqlite3.connect(self.db)
        try:
            con.execute(
                "UPDATE auth_login_attempts SET window_started=? WHERE client_key='client'",
                (time.time()-901,)
            )
            con.commit()
        finally:
            con.close()
        token = create_session(self.db, self.password, "client")
        self.assertTrue(verify_session(self.db, token))

    def test_success_clears_failed_attempts(self):
        self.configure()
        with self.assertRaises(ValueError):
            create_session(self.db, "incorrect", "client")
        token = create_session(self.db, self.password, "client")
        self.assertTrue(verify_session(self.db, token))
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM auth_login_attempts").fetchone()[0], 0)
        finally:
            con.close()

    def test_short_password_rejected(self):
        with self.assertRaises(ValueError):
            setup_account(self.db, self.key, self.setup_key, "short")

    def test_middleware_headers_bytes_and_strings(self):
        async def inner(scope, receive, send):
            await send({"type":"http.response.start","status":204,"headers":[]})
            await send({"type":"http.response.body","body":b""})
        middleware = LocalAuthenticationMiddleware(inner, self.db)
        async def call(headers):
            sent = []
            scope = {"type":"http","method":"GET","path":"/api/tasks","headers":headers}
            async def receive():
                return {"type":"http.request","body":b"","more_body":False}
            async def send(message):
                sent.append(message)
            await middleware(scope, receive, send)
            return next(x["status"] for x in sent if x["type"]=="http.response.start")
        self.assertEqual(asyncio.run(call([])), 401)
        self.configure()
        token = create_session(self.db, self.password)
        self.assertEqual(asyncio.run(call([(b"cookie",f"jarvis_session={token}".encode())])), 204)
        self.assertEqual(asyncio.run(call([("cookie",f"jarvis_session={token}") ])), 204)

    def test_browser_middleware_registered_last(self):
        tree = ast.parse((ROOT / "app/main.py").read_text(encoding="utf-8"))
        calls = []
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "add_middleware" and n.args
                and isinstance(n.args[0], ast.Name)):
                calls.append((n.args[0].id,n.lineno))
        a = next(line for name,line in calls if name=="LocalAuthenticationMiddleware")
        b = next(line for name,line in calls if name=="LocalBrowserSecurityMiddleware")
        self.assertLess(a,b)

if __name__ == "__main__":
    unittest.main()
