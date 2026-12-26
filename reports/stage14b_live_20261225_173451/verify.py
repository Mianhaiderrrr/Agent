import sys,time,json,urllib.request,urllib.error,http.cookiejar,sqlite3,traceback
from pathlib import Path

root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root))
import app.main as main

base="http://127.0.0.1:8773"
db=Path(sys.argv[1])
keypath=Path(sys.argv[2])
password="Stage14B-Temporary-Test-Password"

def check(ok,name):
    if not ok:
        raise RuntimeError("FAILED: "+name)
    print("PASS: "+name,flush=True)

jar=http.cookiejar.CookieJar()
opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

def request(path,method="GET",data=None,csrf=True):
    headers={"Host":"127.0.0.1:8773","Origin":base}
    if method not in ("GET","HEAD","OPTIONS") and csrf:
        headers["X-Jarvis-Request"]="1"
    body=json.dumps(data).encode() if data is not None else None
    if body is not None:
        headers["Content-Type"]="application/json"
    req=urllib.request.Request(base+path,data=body,headers=headers,method=method)
    try:
        with opener.open(req,timeout=8) as r:
            return r.status,r.read().decode(),r.headers
    except urllib.error.HTTPError as e:
        return e.code,e.read().decode(),e.headers

try:
    ready=False
    for _ in range(60):
        try:
            s,_,_=request("/api/auth/status")
            if s==200:
                ready=True
                break
        except Exception:
            time.sleep(.25)
    check(ready,"ISOLATED_SERVER_READY")

    # Confirm the actual frontend is served.
    s,html,_=request("/")
    check(s==200,"FRONTEND_HTTP_RESPONSE")
    check('id="logoutButton"' in html,"LOGOUT_BUTTON_SERVED")
    check("async function logout" in html,"LOGOUT_HANDLER_SERVED")
    check("r.status===401" in html,"SESSION_EXPIRY_HANDLER_SERVED")
    check('protectedGrid.style.display="none"' in html,
          "EXPIRED_SESSION_HIDES_PRIVATE_UI")
    check('loginPanel.style.display="block"' in html,
          "EXPIRED_SESSION_RESTORES_LOGIN_UI")

    # Create isolated account and authenticate.
    setup_key=keypath.read_text(encoding="utf-8").strip()
    s,_,_=request("/api/auth/setup","POST",
                  {"setup_key":setup_key,"password":password})
    check(s in (200,201),"ISOLATED_ACCOUNT_SETUP")
    check(not keypath.exists(),"ONE_TIME_KEY_CONSUMED")

    s,_,_=request("/api/auth/login","POST",{"password":password})
    check(s==200,"LOGIN")

    protected=[
        r.path for r in main.app.routes
        if getattr(r,"path","").startswith("/api/")
        and r.path not in (
            "/api/auth/status","/api/auth/setup","/api/auth/login"
        )
        and "GET" in (getattr(r,"methods",None) or set())
    ]
    check(bool(protected),"PROTECTED_ROUTE_FOUND")
    path=protected[0]

    s,_,_=request(path)
    check(s==200,"RESTORED_SESSION_PRIVATE_ACCESS")

    # Verify normal logout.
    s,_,_=request("/api/auth/logout","POST",{})
    check(s==200,"LOGOUT")
    s,_,_=request(path)
    check(s in (401,403),"LOGOUT_REVOKES_SESSION")

    # Login again, then expire the isolated database session.
    s,_,_=request("/api/auth/login","POST",{"password":password})
    check(s==200,"SECOND_LOGIN")

    with sqlite3.connect(str(db)) as con:
        con.execute("UPDATE auth_sessions SET expires_at=1")
        con.commit()

    s,_,_=request(path)
    check(s in (401,403),"EXPIRED_SESSION_REJECTED_BY_SERVER")

    print("STAGE14B_LIVE_VERIFICATION=PASS")

except Exception:
    traceback.print_exc()
    raise
