import ast, re
from pathlib import Path

root = Path.cwd()
main_path = root / "app" / "main.py"
html_path = root / "app" / "static" / "index.html"

module = r'''
from __future__ import annotations
import ipaddress
from urllib.parse import urlsplit
from starlette.responses import JSONResponse

def _loopback_host(value):
    try:
        parsed = urlsplit("//" + value)
        host = parsed.hostname
        return bool(host and (
            host.casefold() == "localhost" or
            ipaddress.ip_address(host).is_loopback
        ))
    except Exception:
        return False

class LocalBrowserSecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        headers = {k.decode().lower(): v.decode()
                   for k, v in scope.get("headers", [])}
        host = headers.get("host", "")
        origin = headers.get("origin")
        method = scope.get("method", "GET").upper()
        path = scope.get("path", "")

        async def reject():
            response = JSONResponse(
                {"detail": "Local browser security check failed"},
                status_code=403,
                headers={"Cache-Control": "no-store"}
            )
            await response(scope, receive, send)

        if not _loopback_host(host):
            return await reject()

        if path.startswith("/api/") and origin:
            try:
                parsed = urlsplit(origin)
                if (parsed.scheme != "http" or
                    parsed.netloc.casefold() != host.casefold() or
                    not _loopback_host(parsed.netloc)):
                    return await reject()
            except Exception:
                return await reject()

        if path.startswith("/api/") and method not in (
            "GET", "HEAD", "OPTIONS"
        ):
            if headers.get("x-jarvis-request") != "1":
                return await reject()

        await self.app(scope, receive, send)
'''

main = main_path.read_text(encoding="utf-8-sig")
tree = ast.parse(main)

if "LocalBrowserSecurityMiddleware" not in main:
    imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    apps = [
        n for n in tree.body
        if isinstance(n, (ast.Assign, ast.AnnAssign))
        and any(
            isinstance(t, ast.Name) and t.id == "app"
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
        )
    ]
    if not imports or len(apps) != 1:
        raise RuntimeError("Could not uniquely locate imports and FastAPI app assignment.")

    lines = main.splitlines(keepends=True)
    import_line = max(n.end_lineno for n in imports)
    app_line = apps[0].end_lineno

    lines.insert(app_line, "app.add_middleware(LocalBrowserSecurityMiddleware)\n")
    lines.insert(import_line, "from app.local_security import LocalBrowserSecurityMiddleware\n")
    main_path.write_text("".join(lines), encoding="utf-8")

(root / "app" / "local_security.py").write_text(module, encoding="utf-8")

tests = r'''
import unittest
from app.local_security import _loopback_host

class LocalSecurityTests(unittest.TestCase):
    def test_localhost(self):
        self.assertTrue(_loopback_host("localhost:8765"))
    def test_ipv4_loopback(self):
        self.assertTrue(_loopback_host("127.0.0.1:8765"))
    def test_ipv6_loopback(self):
        self.assertTrue(_loopback_host("[::1]:8765"))
    def test_remote_rejected(self):
        self.assertFalse(_loopback_host("192.168.1.10:8765"))
    def test_invalid_rejected(self):
        self.assertFalse(_loopback_host("invalid host"))

if __name__ == "__main__":
    unittest.main()
'''
(root / "tests" / "test_local_security.py").write_text(tests, encoding="utf-8")

html = html_path.read_text(encoding="utf-8-sig")
pattern = r'async function api\(path,opts=\{\}\)\{const r=await fetch\(path,opts\);if\(!r\.ok\)throw new Error\(\(await r\.text\(\)\)\.slice\(0,500\)\);return r\.json\(\)\}'
replacement = 'async function api(path,opts={}){const method=(opts.method||"GET").toUpperCase();const headers=new Headers(opts.headers||{});if(method!=="GET"&&method!=="HEAD")headers.set("X-Jarvis-Request","1");const r=await fetch(path,{...opts,headers});if(!r.ok)throw new Error((await r.text()).slice(0,500));return r.json()}'
html, count = re.subn(pattern, lambda m: replacement, html, count=1)
if count != 1 and "X-Jarvis-Request" not in html:
    raise RuntimeError("Could not locate frontend API helper.")
html_path.write_text(html, encoding="utf-8")
print("PATCH=APPLIED")
