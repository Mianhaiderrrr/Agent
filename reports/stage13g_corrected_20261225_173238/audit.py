import sys, hashlib, subprocess, json
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
report = []

def check(ok, name):
    report.append((name, bool(ok)))
    print(("PASS: " if ok else "FAIL: ") + name, flush=True)

expected = {
 "app/local_auth.py": "f7c86d200688dbc96279d7cb9d9395d8e9222b4c71048f0ba86409868dbe7071",
 "app/local_security.py": "5a68de7bf0814f502732593ba2ea5e0b4d19a0e8fee293318f285d24e227f5e8",
 "app/main.py": "a82e366c843908419e155d6124c65c75da5069af33dac96e6352d1c11d2a99d8",
 "app/static/index.html": "4cb94a3b2d012fa3bcb9eaa7b1332d5f76e1125791d2f28d83b673c85a9b09a2"
}
sources = {}
for name, digest in expected.items():
    p = root/name
    raw = p.read_bytes()
    sources[name] = raw.decode("utf-8-sig").casefold()
    check(hashlib.sha256(raw).hexdigest() == digest, "SOURCE_HASH_" + name.replace("/","_"))

auth = sources["app/local_auth.py"]
security = sources["app/local_security.py"]
main = sources["app/main.py"]
frontend = sources["app/static/index.html"]

check("pbkdf2_hmac" in auth and "310_000" in auth, "PBKDF2_310000_ITERATIONS")
check("compare_digest" in auth, "CONSTANT_TIME_PASSWORD_COMPARISON")
check("token_urlsafe" in auth and "token_hash" in auth, "OPAQUE_HASHED_SESSION")
check("expires_at" in auth, "SESSION_EXPIRY")
check("auth_login_attempts" in auth and "900" in auth, "LOGIN_RATE_LIMIT")
check("unlink" in auth, "ONE_TIME_SETUP_KEY_CONSUMPTION")

check("httponly=true" in main, "HTTPONLY_COOKIE")
check('samesite="strict"' in main, "SAMESITE_STRICT_COOKIE")
check("secure=false" in main, "LOOPBACK_HTTP_COOKIE_CONFIGURATION")
check("max_age=12 * 60 * 60" in main, "TWELVE_HOUR_COOKIE_LIFETIME")
check("localauthenticationmiddleware" in main, "AUTH_MIDDLEWARE")
check("localbrowsersecuritymiddleware" in main, "BROWSER_SECURITY_MIDDLEWARE")

check('headers.get("x-jarvis-request") != "1"' in security,
      "CSRF_MUTATION_HEADER_ENFORCEMENT")
check('headers.get("origin")' in security and "urlsplit(origin)" in security,
      "ORIGIN_PARSING")
check("parsed.netloc.casefold() != host.casefold()" in security,
      "SAME_ORIGIN_HOST_MATCH")
check("ipaddress.ip_address(host).is_loopback" in security,
      "LOOPBACK_HOST_VALIDATION")

check("/api/auth/logout" in main, "LOGOUT_ENDPOINT")
check("x-jarvis-request" in frontend, "FRONTEND_CSRF_HEADER")
check("async function logout" in frontend, "FRONTEND_LOGOUT_HANDLER")

compile_errors = []
pyfiles = list((root/"app").rglob("*.py")) + list((root/"tests").rglob("*.py"))
for p in pyfiles:
    try:
        compile(p.read_bytes().decode("utf-8-sig"), str(p), "exec")
    except Exception as e:
        compile_errors.append(f"{p}: {e}")
check(not compile_errors, f"PYTHON_COMPILE_{len(pyfiles)}_FILES")
for e in compile_errors:
    print(e)

result = subprocess.run(
    [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
    cwd=root, capture_output=True, text=True, timeout=240
)
(Path(__file__).parent/"tests.log").write_text(
    result.stdout + "\n" + result.stderr, encoding="utf-8"
)
check(result.returncode == 0, "FULL_REGRESSION_SUITE")
if result.returncode:
    print((result.stdout + result.stderr)[-4000:])

failed = [name for name, ok in report if not ok]
summary = {"checks":len(report), "passed":len(report)-len(failed),
           "failed":failed}
(Path(__file__).parent/"summary.json").write_text(
    json.dumps(summary, indent=2), encoding="utf-8"
)
print(f"STAGE13G={'PASS' if not failed else 'FAILED'}")
sys.exit(bool(failed))
