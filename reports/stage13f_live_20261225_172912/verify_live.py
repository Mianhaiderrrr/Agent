import sys, time, json, urllib.request, urllib.error, http.cookiejar
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

import app.main as main

base = "http://127.0.0.1:8773"
key_path = Path(sys.argv[1])
password = "Stage13F-Test-Password-Only"

def check(condition, label):
    if not condition:
        raise RuntimeError("FAIL: " + label)
    print("PASS: " + label, flush=True)

def request(path, method="GET", data=None, jar=None, csrf=True):
    headers = {
        "Host": "127.0.0.1:8773",
        "Origin": base,
        "Accept": "application/json"
    }
    if csrf and method not in ("GET", "HEAD", "OPTIONS"):
        headers["X-Jarvis-Request"] = "1"
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(
            jar if jar is not None else http.cookiejar.CookieJar()
        )
    )
    req = urllib.request.Request(base + path, data=body, headers=headers, method=method)
    try:
        with opener.open(req, timeout=8) as response:
            return response.status, response.read().decode(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(), error.headers

def payload(text):
    try:
        return json.loads(text)
    except Exception:
        return {}

# Confirm the actual API request fields before testing.
source = Path(main.__file__).read_text(encoding="utf-8-sig")
check("/api/auth/setup" in source and "/api/auth/login" in source, "AUTH_ROUTES_PRESENT")
check("setup_key" in source and "password" in source, "AUTH_FIELDS_PRESENT")
check('id="logoutButton"' in (root / "app/static/index.html").read_text(encoding="utf-8-sig"),
      "FRONTEND_LOGOUT_BUTTON_PRESENT")
html = (root / "app/static/index.html").read_text(encoding="utf-8-sig")
check('onclick="logout()"' in html and "/api/auth/logout" in html,
      "FRONTEND_LOGOUT_HANDLER_PRESENT")

# Discover request body contracts from the actual endpoint handlers.
import ast
tree = ast.parse(source)
setup_fields = set()
login_fields = set()
for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        segment = ast.get_source_segment(source, node) or ""
        if node.name == "post_auth_setup":
            setup_fields.update(x for x in ("setup_key", "password") if x in segment)
        if node.name == "post_auth_login":
            login_fields.update(x for x in ("password",) if x in segment)
check({"setup_key", "password"}.issubset(setup_fields), "SETUP_CONTRACT_CONFIRMED")
check("password" in login_fields, "LOGIN_CONTRACT_CONFIRMED")

jar = http.cookiejar.CookieJar()

# Wait for isolated server readiness.
ready = False
for _ in range(50):
    try:
        status, body, _ = request("/api/auth/status", jar=jar)
        if status == 200:
            ready = True
            break
    except Exception:
        time.sleep(0.2)
check(ready, "ISOLATED_SERVER_READY")

key = key_path.read_text(encoding="utf-8").strip()
check(bool(key), "ISOLATED_SETUP_KEY_AVAILABLE")

status, body, headers = request(
    "/api/auth/setup", "POST",
    {"setup_key": key, "password": password}, jar
)
check(status in (200, 201), "FIRST_ACCOUNT_SETUP")

check(not key_path.exists(), "SETUP_KEY_CONSUMED")

status, body, headers = request(
    "/api/auth/login", "POST", {"password": password}, jar
)
check(status == 200, "VALID_LOGIN")
cookie_headers = headers.get_all("Set-Cookie") or []
cookie_text = "; ".join(cookie_headers)
check("HttpOnly" in cookie_text and "SameSite=Strict" in cookie_text,
      "SECURE_SESSION_COOKIE_FLAGS")

status, body, _ = request("/api/status", jar=jar)
check(status == 200, "AUTHENTICATED_PRIVATE_API")

status, body, _ = request("/api/auth/logout", "POST", {}, jar, csrf=False)
check(status in (400, 403), "CSRF_REJECTS_MISSING_HEADER")

status, body, _ = request("/api/auth/logout", "POST", {}, jar)
check(status == 200, "API_LOGOUT")

status, body, _ = request("/api/status", jar=jar)
check(status in (401, 403), "REVOKED_SESSION_REJECTED")

status, body, _ = request(
    "/api/auth/login", "POST", {"password": password}, jar
)
check(status == 200, "LOGIN_AFTER_LOGOUT")

status, body, _ = request("/api/status", jar=jar)
check(status == 200, "NEW_SESSION_AUTHENTICATED")

print("STAGE13F_LIVE_VERIFICATION=PASS")
