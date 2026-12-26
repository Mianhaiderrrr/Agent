import sys, time, json, urllib.request, urllib.error, http.cookiejar, traceback
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
import app.main as main

base = "http://127.0.0.1:8773"
key_path = Path(sys.argv[1])
password = "Stage13F-Retry-Temporary-Password"

def check(ok, label):
    if not ok:
        raise RuntimeError("FAILED CHECK: " + label)
    print("PASS: " + label, flush=True)

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

def req(path, method="GET", data=None, csrf=True):
    headers = {"Host":"127.0.0.1:8773", "Origin":base}
    if method not in ("GET","HEAD","OPTIONS") and csrf:
        headers["X-Jarvis-Request"] = "1"
    body = json.dumps(data).encode() if data is not None else None
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(base+path, data=body, headers=headers, method=method)
    try:
        response = opener.open(request, timeout=8)
        return response.status, response.read().decode(), response.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), e.headers

try:
    ready = False
    for _ in range(60):
        try:
            s, _, _ = req("/api/auth/status")
            if s == 200:
                ready = True
                break
        except Exception:
            time.sleep(.25)
    check(ready, "ISOLATED_SERVER_READY")
    check(key_path.exists(), "SETUP_KEY_EXISTS")

    key = key_path.read_text(encoding="utf-8").strip()
    s, body, _ = req("/api/auth/setup","POST",{"setup_key":key,"password":password})
    check(s in (200,201), "FIRST_ACCOUNT_SETUP")
    check(not key_path.exists(), "SETUP_KEY_CONSUMED")

    s, body, headers = req("/api/auth/login","POST",{"password":password})
    check(s == 200, "VALID_LOGIN")

    cookies = headers.get_all("Set-Cookie") or []
    cookie_text = " ".join(cookies).casefold()
    check(bool(cookies), "SESSION_COOKIE_RETURNED")
    check("httponly" in cookie_text, "HTTPONLY_COOKIE")
    check("samesite=strict" in cookie_text, "SAMESITE_STRICT_COOKIE")
    check(any(c.name == "jarvis_session" for c in jar), "COOKIE_STORED")

    # Find an actual protected API route from the application.
    public = {"/api/auth/status","/api/auth/setup","/api/auth/login","/api/auth/logout"}
    protected = [
        r.path for r in main.app.routes
        if getattr(r, "path", "").startswith("/api/")
        and r.path not in public
        and "GET" in (getattr(r, "methods", None) or set())
    ]
    check(bool(protected), "PROTECTED_GET_ROUTE_DISCOVERED")
    path = protected[0]
    s, body, _ = req(path)
    check(s == 200, "AUTHENTICATED_PRIVATE_API")

    s, _, _ = req("/api/auth/logout","POST",{},csrf=False)
    check(s in (400,403), "CSRF_REJECTS_MISSING_HEADER")

    s, _, _ = req("/api/auth/logout","POST",{})
    check(s == 200, "LOGOUT")

    s, _, _ = req(path)
    check(s in (401,403), "REVOKED_SESSION_REJECTED")

    s, _, _ = req("/api/auth/login","POST",{"password":password})
    check(s == 200, "LOGIN_AFTER_LOGOUT")
    s, _, _ = req(path)
    check(s == 200, "NEW_SESSION_AUTHENTICATED")

    print("STAGE13F_LIVE_VERIFICATION=PASS")
except Exception:
    traceback.print_exc()
    raise
