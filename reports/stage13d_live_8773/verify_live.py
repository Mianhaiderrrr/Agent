import json, sys, time, urllib.request, urllib.error, http.cookiejar
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

BASE = "http://127.0.0.1:8773"
KEY = Path(sys.argv[1])

def request(path, method="GET", payload=None, csrf=True, jar=None):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Origin": BASE}
    if csrf:
        headers["X-Jarvis-Request"] = "1"
    if data is not None:
        headers["Content-Type"] = "application/json"
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar if jar is not None else http.cookiejar.CookieJar())
    )
    req = urllib.request.Request(
        BASE + path, data=data, headers=headers, method=method
    )
    try:
        with opener.open(req, timeout=8) as r:
            print("RAW_RESPONSE_HEADERS:", list(r.headers.items()))
            return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")

def check(label, condition, detail=""):
    if not condition:
        raise RuntimeError("FAIL: " + label + " " + detail)
    print("PASS:", label)

# Wait for isolated server startup.
ready = False
for _ in range(40):
    try:
        status, body = request("/api/auth/status")
        if status == 200:
            ready = True
            break
    except Exception:
        time.sleep(0.5)
check("ISOLATED_SERVER_READY", ready)

status, _ = request("/api/tasks")
check("PRIVATE_API_REJECTS_ANONYMOUS", status == 401, str(status))

if not KEY.is_file():
    raise RuntimeError("Isolated setup key was not generated")
setup_key = KEY.read_text(encoding="utf-8").strip()

# Discover the actual Pydantic request field names.
import app.main as main
fields = getattr(main.AuthSetupIn, "model_fields", None)
if fields is None:
    fields = main.AuthSetupIn.__fields__

setup_payload = {}
for name in fields:
    if "password" in name:
        setup_payload[name] = "Jarvis-Live-Test-Password-2026!"
    elif "key" in name:
        setup_payload[name] = setup_key
    else:
        field = fields[name]
        required = field.is_required() if hasattr(field, "is_required") else field.required
        if required:
            raise RuntimeError("Unexpected required setup field: " + name)

jar = http.cookiejar.CookieJar()
status, body = request("/api/auth/setup", "POST", setup_payload, jar=jar)
check("FIRST_ACCOUNT_SETUP", status in (200, 201), str(status) + " " + body[:200])
check("SETUP_KEY_CONSUMED", not KEY.exists())

status, _ = request("/api/tasks", jar=jar)
check("PRIVATE_API_STILL_REQUIRES_LOGIN", status == 401, str(status))

login = {"password": "Jarvis-Live-Test-Password-2026!"}
status, body = request("/api/auth/login", "POST", login, jar=jar)
print("LOGIN_HTTP_STATUS:", status)
print("LOGIN_RESPONSE_BODY:", body[:300])
print("COOKIE_JAR_AFTER_LOGIN:", [(c.name, c.domain, c.path, c.secure) for c in jar])
check("VALID_LOGIN", status == 200, str(status) + " " + body[:200])
check("SESSION_COOKIE_CREATED", any(c.name == "jarvis_session" for c in jar))

status, body = request("/api/tasks", jar=jar)
check("AUTHENTICATED_PRIVATE_API", status != 401, str(status))

status, _ = request("/api/auth/logout", "POST", {}, csrf=False, jar=jar)
check("CSRF_REJECTS_MISSING_HEADER", status in (400, 403), str(status))

status, body = request("/api/auth/logout", "POST", {}, jar=jar)
check("LOGOUT", status == 200, str(status) + " " + body[:200])

status, _ = request("/api/tasks", jar=jar)
check("REVOKED_SESSION_REJECTED", status == 401, str(status))

for i in range(5):
    status, _ = request("/api/auth/login", "POST",
                        {"password": "Definitely-Wrong-Password!"})
    check("INVALID_LOGIN_" + str(i+1), status == 401, str(status))

status, body = request("/api/auth/login", "POST", login)
check("LOGIN_RATE_LIMIT", status == 429, str(status) + " " + body[:200])

print("LIVE_AUTHENTICATION=PASS")



