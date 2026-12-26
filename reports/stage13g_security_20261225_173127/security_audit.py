import sys, ast, hashlib, subprocess, json, re
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
report = []

def check(ok, name, detail=""):
    status = "PASS" if ok else "FAIL"
    report.append((status, name, detail))
    print(f"{status}: {name}" + (f" — {detail}" if detail else ""), flush=True)

files = [
    root/"app/local_auth.py",
    root/"app/local_security.py",
    root/"app/main.py",
    root/"app/static/index.html",
    root/"tests/test_local_auth.py",
]

before = {
    str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in files if p.exists()
}

try:
    auth_path = root/"app/local_auth.py"
    security_path = root/"app/local_security.py"
    main_path = root/"app/main.py"
    frontend_path = root/"app/static/index.html"

    auth = auth_path.read_text(encoding="utf-8-sig")
    security = security_path.read_text(encoding="utf-8-sig")
    main = main_path.read_text(encoding="utf-8-sig")
    frontend = frontend_path.read_text(encoding="utf-8-sig")

    tree = ast.parse(auth)
    functions = {
        n.name: n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    check("pbkdf2_hmac" in auth and "sha256" in auth,
          "PASSWORD_HASHING_ALGORITHM")
    check("310000" in auth,
          "PASSWORD_HASH_ITERATIONS")
    check("compare_digest" in auth,
          "CONSTANT_TIME_COMPARISON")
    check("token_urlsafe" in auth and "token_hash" in auth,
          "OPAQUE_SESSION_TOKEN_HASHING")
    check("expires_at" in auth,
          "SESSION_EXPIRY_IMPLEMENTED")
    check("SameSite" in main and "HttpOnly" in main,
          "COOKIE_SECURITY_FLAGS")
    check("Strict" in main,
          "STRICT_SAMESITE_POLICY")
    check("auth_login_attempts" in auth,
          "LOGIN_RATE_LIMIT_STORAGE")
    check("900" in auth and "5" in auth,
          "LOGIN_RATE_LIMIT_WINDOW_AND_THRESHOLD")
    check("unlink" in auth,
          "ONE_TIME_SETUP_KEY_CONSUMPTION")

    middleware = main[main.find("LocalAuthenticationMiddleware"):]
    check("LocalAuthenticationMiddleware" in main,
          "AUTH_MIDDLEWARE_REGISTERED")
    check("LocalBrowserSecurityMiddleware" in main,
          "BROWSER_SECURITY_MIDDLEWARE_REGISTERED")

    route_names = set(re.findall(
        r'@app\.(?:get|post|put|patch|delete)\(\s*["\'](/api/[^"\']+)',
        main
    ))
    public = {
        "/api/auth/status",
        "/api/auth/setup",
        "/api/auth/login"
    }
    check(public.issubset(route_names),
          "AUTH_PUBLIC_ENDPOINTS_PRESENT")
    check("/api/auth/logout" in route_names,
          "LOGOUT_ENDPOINT_PRESENT")

    check("X-Jarvis-Request" in security,
          "CSRF_HEADER_ENFORCEMENT")
    check("Origin" in security and "Host" in security,
          "ORIGIN_AND_HOST_VALIDATION")
    check("localhost" in security and "is_loopback" in security,
          "LOOPBACK_HOST_RESTRICTION")

    check("X-Jarvis-Request" in frontend,
          "FRONTEND_CSRF_HEADER")
    check("async function logout" in frontend,
          "FRONTEND_LOGOUT_HANDLER")

    # Compile all application and test Python sources without modifying them.
    compile_errors = []
    source_files = list((root/"app").rglob("*.py")) + list((root/"tests").rglob("*.py"))
    for path in source_files:
        try:
            compile(path.read_bytes().decode("utf-8-sig"), str(path), "exec")
        except Exception as exc:
            compile_errors.append(f"{path.relative_to(root)}: {exc}")
    check(not compile_errors, "PYTHON_COMPILE", f"{len(source_files)} files")
    if compile_errors:
        for error in compile_errors:
            print(error)

    # Full regression suite.
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover",
         "-s", "tests", "-p", "test_*.py"],
        cwd=root, capture_output=True, text=True, timeout=240
    )
    (Path(__file__).parent/"unittest.log").write_text(
        result.stdout + "\n" + result.stderr, encoding="utf-8"
    )
    check(result.returncode == 0, "FULL_REGRESSION_SUITE",
          f"exit={result.returncode}")
    if result.returncode:
        print((result.stdout + result.stderr)[-5000:])

    after = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in files if p.exists()
    }
    check(before == after, "SOURCE_INTEGRITY_UNCHANGED")

except Exception as exc:
    check(False, "AUDIT_EXECUTION", repr(exc))

failed = [x for x in report if x[0] == "FAIL"]
summary = {
    "audit": "Stage 13G",
    "checks": len(report),
    "passed": len(report)-len(failed),
    "failed": len(failed),
    "results": report
}
(Path(__file__).parent/"summary.json").write_text(
    json.dumps(summary, indent=2), encoding="utf-8"
)
print(f"STAGE13G={'PASS' if not failed else 'FAILED'}")
sys.exit(1 if failed else 0)
