from pathlib import Path
import ast, shutil, subprocess, sys, hashlib

ROOT = Path.cwd()
BACKUP = ROOT / sys.argv[1]
AUTH = ROOT / "app/local_auth.py"
MAIN = ROOT / "app/main.py"
TEST = ROOT / "tests/test_local_auth.py"

targets = [AUTH, MAIN]
if TEST.exists():
    raise RuntimeError("test_local_auth.py already exists; refusing to overwrite it.")

original = {p: p.read_bytes() for p in targets}
created_test = False

def atomic_write(path, data):
    temp = path.with_suffix(path.suffix + ".stage13d.tmp")
    temp.write_bytes(data)
    temp.replace(path)

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one match, found {count}")
    return source.replace(old, new, 1)

try:
    for p in targets:
        shutil.copy2(p, BACKUP / p.name)

    auth = AUTH.read_text(encoding="utf-8")

    auth = replace_once(
        auth,
        '''        con.execute("""
            CREATE TABLE IF NOT EXISTS auth_sessions(
                token_hash TEXT PRIMARY KEY,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
        """)
''',
        '''        con.execute("""
            CREATE TABLE IF NOT EXISTS auth_sessions(
                token_hash TEXT PRIMARY KEY,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
        """)
        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_auth_sessions_expiry
            ON auth_sessions(expires_at)
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS auth_login_attempts(
                client_key TEXT PRIMARY KEY,
                failed_count INTEGER NOT NULL,
                window_started REAL NOT NULL
            )
        """)
''',
        "auth database schema"
    )

    start = auth.index("def create_session(")
    end = auth.index("\ndef revoke_session(", start)

    auth = auth[:start] + '''LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 5

def create_session(db_path, password, client_key="local"):
    client_key = str(client_key or "local")[:128]
    now = time.time()
    error = None
    token = None

    with _connect(db_path) as con:
        con.execute("BEGIN IMMEDIATE")

        attempt = con.execute(
            "SELECT failed_count, window_started FROM auth_login_attempts "
            "WHERE client_key=?",
            (client_key,)
        ).fetchone()

        if attempt and now - attempt["window_started"] < LOGIN_WINDOW_SECONDS:
            if attempt["failed_count"] >= LOGIN_MAX_FAILURES:
                error = "Too many login attempts. Try again later."
        elif attempt:
            con.execute(
                "DELETE FROM auth_login_attempts WHERE client_key=?",
                (client_key,)
            )
            attempt = None

        user = con.execute(
            "SELECT salt,password_hash FROM auth_users WHERE id=1"
        ).fetchone()

        if error is None and not user:
            error = "Account setup is required."

        if error is None:
            candidate = _hash_password(password, bytes(user["salt"]))

            if not hmac.compare_digest(candidate, bytes(user["password_hash"])):
                if attempt:
                    con.execute(
                        "UPDATE auth_login_attempts "
                        "SET failed_count=failed_count+1 WHERE client_key=?",
                        (client_key,)
                    )
                else:
                    con.execute(
                        "INSERT INTO auth_login_attempts VALUES(?,?,?)",
                        (client_key, 1, now)
                    )
                error = "Invalid password."
            else:
                con.execute(
                    "DELETE FROM auth_login_attempts WHERE client_key=?",
                    (client_key,)
                )
                con.execute(
                    "DELETE FROM auth_sessions WHERE expires_at<=?",
                    (now,)
                )
                token = secrets.token_urlsafe(32)
                con.execute(
                    "INSERT INTO auth_sessions VALUES(?,?,?)",
                    (_token_hash(token), now, now + SESSION_SECONDS)
                )

        con.commit()

    if error:
        raise ValueError(error)
    return token

def verify_session(db_path, token):
    if not token or len(token) > 256:
        return False

    now = time.time()
    with _connect(db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "DELETE FROM auth_sessions WHERE expires_at<=?",
            (now,)
        )
        row = con.execute(
            "SELECT expires_at FROM auth_sessions WHERE token_hash=?",
            (_token_hash(token),)
        ).fetchone()
        con.commit()

    return bool(row and row["expires_at"] > now)
''' + auth[end:]

    atomic_write(AUTH, auth.encode("utf-8"))

    main = MAIN.read_text(encoding="utf-8")

    main = replace_once(
        main,
        '''app.add_middleware(LocalBrowserSecurityMiddleware)
AUTH_KEY_PATH = ROOT / 'reports' / 'jarvis_setup_key.txt'
app.add_middleware(LocalAuthenticationMiddleware, db_path=DB_PATH)
''',
        '''AUTH_KEY_PATH = ROOT / 'reports' / 'jarvis_setup_key.txt'
# Starlette places the most recently added middleware outermost.
# Browser-origin checks must run before authentication.
app.add_middleware(LocalAuthenticationMiddleware, db_path=DB_PATH)
app.add_middleware(LocalBrowserSecurityMiddleware)
''',
        "middleware ordering"
    )

    main = replace_once(
        main,
        '''def post_auth_login(body: AuthLoginIn, response: Response):
    try:
        token = create_session(DB_PATH, body.password)
    except ValueError as exc:
        raise HTTPException(401, str(exc))
''',
        '''def post_auth_login(body: AuthLoginIn, request: Request, response: Response):
    client_key = request.client.host if request.client else "local"
    try:
        token = create_session(DB_PATH, body.password, client_key)
    except ValueError as exc:
        code = 429 if str(exc).startswith("Too many login attempts") else 401
        raise HTTPException(code, str(exc))
''',
        "login endpoint rate limit integration"
    )

    atomic_write(MAIN, main.encode("utf-8"))

    test_source = r'''import asyncio
import ast
import hashlib
import sqlite3
import tempfile
import time
import unittest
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
        self.root = Path(self.temp.name)
        self.db = self.root / "auth.sqlite3"
        self.key = self.root / "setup.key"
        init_auth(self.db, self.key)
        self.setup_key = self.key.read_text().strip()
        self.password = "Valid-Test-Password-123!"

    def tearDown(self):
        self.temp.cleanup()

    def configure(self):
        setup_account(self.db, self.key, self.setup_key, self.password)

    def test_setup_consumes_key_and_is_one_time(self):
        self.configure()
        self.assertFalse(self.key.exists())
        with self.assertRaises(ValueError):
            setup_account(self.db, self.key, self.setup_key, self.password)

    def test_password_is_not_stored_as_plaintext(self):
        self.configure()
        with sqlite3.connect(self.db) as con:
            row = con.execute(
                "SELECT salt,password_hash FROM auth_users WHERE id=1"
            ).fetchone()
        self.assertNotEqual(row[1], self.password.encode())
        self.assertEqual(len(row[0]), 16)
        self.assertEqual(len(row[1]), 32)

    def test_session_hash_revocation_and_expiry_cleanup(self):
        self.configure()
        token = create_session(self.db, self.password, "test-client")
        self.assertTrue(verify_session(self.db, token))

        with sqlite3.connect(self.db) as con:
            stored = con.execute(
                "SELECT token_hash FROM auth_sessions"
            ).fetchone()[0]
        self.assertEqual(stored, _token_hash(token))
        self.assertNotEqual(stored, token)

        with sqlite3.connect(self.db) as con:
            con.execute(
                "UPDATE auth_sessions SET expires_at=?",
                (time.time() - 1,)
            )

        self.assertFalse(verify_session(self.db, token))
        with sqlite3.connect(self.db) as con:
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0],
                0
            )

        token2 = create_session(self.db, self.password, "test-client")
        revoke_session(self.db, token2)
        self.assertFalse(verify_session(self.db, token2))

    def test_login_rate_limit_and_window_reset(self):
        self.configure()
        for _ in range(LOGIN_MAX_FAILURES):
            with self.assertRaisesRegex(ValueError, "Invalid password"):
                create_session(self.db, "wrong-password", "test-client")

        with self.assertRaisesRegex(ValueError, "Too many"):
            create_session(self.db, self.password, "test-client")

        with sqlite3.connect(self.db) as con:
            con.execute(
                "UPDATE auth_login_attempts SET window_started=? "
                "WHERE client_key=?",
                (time.time() - 16 * 60, "test-client")
            )

        token = create_session(self.db, self.password, "test-client")
        self.assertTrue(verify_session(self.db, token))

    def test_successful_login_clears_failure_counter(self):
        self.configure()
        with self.assertRaises(ValueError):
            create_session(self.db, "wrong-password", "test-client")
        token = create_session(self.db, self.password, "test-client")
        self.assertTrue(verify_session(self.db, token))
        with sqlite3.connect(self.db) as con:
            count = con.execute(
                "SELECT COUNT(*) FROM auth_login_attempts"
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_password_length_validation(self):
        with self.assertRaises(ValueError):
            setup_account(self.db, self.key, self.setup_key, "short")

    def test_middleware_protects_api_and_allows_auth_status(self):
        async def inner(scope, receive, send):
            await send({
                "type": "http.response.start",
                "status": 204,
                "headers": []
            })
            await send({"type": "http.response.body", "body": b""})

        middleware = LocalAuthenticationMiddleware(inner, self.db)

        async def request(path, headers=()):
            sent = []
            scope = {
                "type": "http",
                "method": "GET",
                "path": path,
                "headers": list(headers)
            }
            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}
            async def send(message):
                sent.append(message)
            await middleware(scope, receive, send)
            return next(x["status"] for x in sent if x["type"] == "http.response.start")

        self.assertEqual(asyncio.run(request("/api/auth/status")), 204)
        self.assertEqual(asyncio.run(request("/api/tasks")), 401)
        self.configure()
        token = create_session(self.db, self.password)
        cookie = ("cookie", f"jarvis_session={token}".encode())
        self.assertEqual(asyncio.run(request("/api/tasks", [cookie])), 204)

    def test_browser_security_is_registered_outermost(self):
        source = (ROOT / "app/main.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        calls = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "add_middleware" and node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Name):
                        calls.append((arg.id, node.lineno))
        auth_line = next(line for name, line in calls if name == "LocalAuthenticationMiddleware")
        browser_line = next(line for name, line in calls if name == "LocalBrowserSecurityMiddleware")
        self.assertLess(auth_line, browser_line)

if __name__ == "__main__":
    unittest.main()
'''
    atomic_write(TEST, test_source.encode("utf-8"))
    created_test = True

    for p in [AUTH, MAIN, TEST]:
        ast.parse(p.read_text(encoding="utf-8"))
        print("COMPILE_SOURCE_PASS", p.relative_to(ROOT))

    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=ROOT
    )
    if result.returncode:
        raise RuntimeError(f"Test suite failed: exit={result.returncode}")

    print("STAGE13D_TESTS=PASS")
    for p in [AUTH, MAIN, TEST]:
        print("SHA256", hashlib.sha256(p.read_bytes()).hexdigest(), p.relative_to(ROOT))
    print("BACKUP_DIR", BACKUP.relative_to(ROOT))
    print("PATCH=APPLIED_AND_TESTED")

except Exception:
    print("PATCH_FAILED: restoring original source files")
    for p, data in original.items():
        atomic_write(p, data)
    if created_test and TEST.exists():
        TEST.unlink()
    print("ROLLBACK=COMPLETED")
    raise
