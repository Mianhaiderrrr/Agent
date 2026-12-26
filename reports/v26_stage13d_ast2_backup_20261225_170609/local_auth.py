from __future__ import annotations
import hashlib
import hmac
import secrets
import sqlite3
import time
from pathlib import Path
from http.cookies import SimpleCookie
from starlette.responses import JSONResponse

COOKIE_NAME = "jarvis_session"
SESSION_SECONDS = 12 * 60 * 60
ITERATIONS = 310_000

def _connect(db_path):
    con = sqlite3.connect(str(db_path), timeout=10)
    con.row_factory = sqlite3.Row
    return con

def _hash_password(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, ITERATIONS
    )

def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

def init_auth(db_path, key_path):
    key_path = Path(key_path)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS auth_users(
                id INTEGER PRIMARY KEY CHECK(id=1),
                salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                created_at REAL NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS auth_sessions(
                token_hash TEXT PRIMARY KEY,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
        """)
        exists = con.execute(
            "SELECT 1 FROM auth_users WHERE id=1"
        ).fetchone()
    if not exists and not key_path.exists():
        key_path.write_text(
            secrets.token_urlsafe(32), encoding="utf-8"
        )

def auth_status(db_path, key_path):
    with _connect(db_path) as con:
        exists = con.execute(
            "SELECT 1 FROM auth_users WHERE id=1"
        ).fetchone()
    return {
        "setup_required": not bool(exists),
        "setup_key_file": str(Path(key_path)) if not exists else None
    }

def setup_account(db_path, key_path, setup_key, password):
    key_path = Path(key_path)
    if not isinstance(password, str) or len(password) < 12 or len(password) > 256:
        raise ValueError("Password must be 12?256 characters.")
    if not key_path.is_file():
        raise ValueError("Setup key is unavailable.")
    expected = key_path.read_text(encoding="utf-8").strip()
    if not hmac.compare_digest(str(setup_key), expected):
        raise ValueError("Invalid setup key.")
    salt = secrets.token_bytes(16)
    digest = _hash_password(password, salt)
    with _connect(db_path) as con:
        if con.execute("SELECT 1 FROM auth_users WHERE id=1").fetchone():
            raise ValueError("Account is already configured.")
        con.execute(
            "INSERT INTO auth_users(id,salt,password_hash,created_at) VALUES(1,?,?,?)",
            (salt, digest, time.time())
        )
    key_path.unlink(missing_ok=True)

def create_session(db_path, password):
    with _connect(db_path) as con:
        user = con.execute(
            "SELECT salt,password_hash FROM auth_users WHERE id=1"
        ).fetchone()
        if not user:
            raise ValueError("Account setup is required.")
        candidate = _hash_password(password, bytes(user["salt"]))
        if not hmac.compare_digest(candidate, bytes(user["password_hash"])):
            raise ValueError("Invalid password.")
        token = secrets.token_urlsafe(32)
        now = time.time()
        con.execute("DELETE FROM auth_sessions WHERE expires_at<=?", (now,))
        con.execute(
            "INSERT INTO auth_sessions VALUES(?,?,?)",
            (_token_hash(token), now, now + SESSION_SECONDS)
        )
    return token

def verify_session(db_path, token):
    if not token or len(token) > 256:
        return False
    with _connect(db_path) as con:
        row = con.execute(
            "SELECT expires_at FROM auth_sessions WHERE token_hash=?",
            (_token_hash(token),)
        ).fetchone()
    return bool(row and row["expires_at"] > time.time())

def revoke_session(db_path, token):
    if token:
        with _connect(db_path) as con:
            con.execute(
                "DELETE FROM auth_sessions WHERE token_hash=?",
                (_token_hash(token),)
            )

def cookie_token(headers):
    raw = headers.get("cookie", "")
    jar = SimpleCookie()
    try:
        jar.load(raw)
        item = jar.get(COOKIE_NAME)
        return item.value if item else None
    except Exception:
        return None

class LocalAuthenticationMiddleware:
    PUBLIC = {
        "/api/auth/status",
        "/api/auth/setup",
        "/api/auth/login"
    }

    def __init__(self, app, db_path):
        self.app = app
        self.db_path = db_path

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if not path.startswith("/api/") or path in self.PUBLIC:
            return await self.app(scope, receive, send)
        headers = {
            k.decode("latin1").lower(): v.decode("latin1")
            for k, v in scope.get("headers", [])
        }
        token = cookie_token(headers)
        if not verify_session(self.db_path, token):
            response = JSONResponse(
                {"detail": "Authentication required."},
                status_code=401,
                headers={"Cache-Control": "no-store"}
            )
            return await response(scope, receive, send)
        await self.app(scope, receive, send)
