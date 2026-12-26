from pathlib import Path
import hashlib

main = Path("app/main.py")
html = Path("app/static/index.html")

source = main.read_text(encoding="utf-8-sig")
page = html.read_text(encoding="utf-8-sig")

imp = "from app.local_security import LocalBrowserSecurityMiddleware"
anchor = "from fastapi import FastAPI, File, HTTPException, UploadFile"
app_anchor = 'app = FastAPI(title="CreatorStudio Jarvis", version="0.1.0")'
old_helper = "async function api(path,opts={}){const r=await fetch(path,opts);if(!r.ok)throw new Error((await r.text()).slice(0,500));return r.json()}"

new_helper = 'async function api(path,opts={}){const method=(opts.method||"GET").toUpperCase();const headers=new Headers(opts.headers||{});if(method!=="GET"&&method!=="HEAD")headers.set("X-Jarvis-Request","1");const r=await fetch(path,{...opts,headers});if(!r.ok)throw new Error((await r.text()).slice(0,500));return r.json()}'

if imp in source or "LocalBrowserSecurityMiddleware" in source:
    raise SystemExit("Middleware already appears installed; refusing duplicate patch.")
if anchor not in source or app_anchor not in source:
    raise SystemExit("Unexpected main.py structure; refusing patch.")
if old_helper not in page:
    raise SystemExit("Frontend API helper differs from audited version; refusing patch.")

middleware = r'''
from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from starlette.responses import JSONResponse


class LocalBrowserSecurityMiddleware:
    """Loopback Host validation and browser CSRF/origin protection.

    This is not authentication against other processes on the same machine.
    """

    def __init__(self, app):
        self.app = app

    @staticmethod
    def _loopback_host(host_header: str) -> bool:
        try:
            parsed = urlsplit("//" + host_header)
            if parsed.username or parsed.password or not parsed.hostname:
                return False
            if parsed.path or parsed.query or parsed.fragment:
                return False
            hostname = parsed.hostname.rstrip(".").lower()
            if hostname == "localhost":
                return True
            return ipaddress.ip_address(hostname).is_loopback
        except (ValueError, TypeError):
            return False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        host_raw = headers.get(b"host", b"").decode("latin-1")
        origin_raw = headers.get(b"origin")
        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()

        reason = None
        if not self._loopback_host(host_raw):
            reason = "A loopback Host header is required."

        if reason is None and path.startswith("/api/") and origin_raw is not None:
            try:
                origin = origin_raw.decode("latin-1")
                parsed = urlsplit(origin)
                if (
                    parsed.scheme != "http"
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                    or parsed.netloc.casefold() != host_raw.casefold()
                    or not self._loopback_host(parsed.netloc)
                ):
                    reason = "Cross-origin API requests are not allowed."
            except (ValueError, UnicodeError):
                reason = "Invalid Origin header."

        if (
            reason is None
            and path.startswith("/api/")
            and method not in ("GET", "HEAD", "OPTIONS")
            and headers.get(b"x-jarvis-request") != b"1"
        ):
            reason = "Missing local browser request protection header."

        if reason:
            response = JSONResponse(
                {"detail": reason},
                status_code=403,
                headers={"Cache-Control": "no-store"},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
'''

tests = r'''
import asyncio
import unittest

from app.local_security import LocalBrowserSecurityMiddleware


class LocalSecurityTests(unittest.TestCase):
    def request(self, path="/api/status", method="GET", headers=None):
        captured = {}
        raw_headers = [(b"host", b"127.0.0.1:8765")]
        raw_headers.extend(
            (k.lower().encode("latin-1"), v.encode("latin-1"))
            for k, v in (headers or {}).items()
        )

        async def inner(scope, receive, send):
            captured["called"] = True
            await send({"type": "http.response.start", "status": 204,
                        "headers": []})
            await send({"type": "http.response.body", "body": b""})

        middleware = LocalBrowserSecurityMiddleware(inner)

        async def run():
            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                if message["type"] == "http.response.start":
                    captured["status"] = message["status"]

            await middleware({
                "type": "http", "asgi": {"version": "3.0"},
                "http_version": "1.1", "method": method,
                "scheme": "http", "path": path, "raw_path": path.encode(),
                "query_string": b"", "root_path": "",
                "headers": raw_headers, "server": ("127.0.0.1", 8765),
                "client": ("127.0.0.1", 12345,
                ),
            }, receive, send)

        asyncio.run(run())
        return captured

    def test_loopback_get_allowed(self):
        result = self.request()
        self.assertEqual(result["status"], 204)
        self.assertTrue(result["called"])

    def test_post_requires_custom_header(self):
        self.assertEqual(self.request(method="POST")["status"], 403)

    def test_post_with_header_allowed(self):
        result = self.request(method="POST", headers={
            "X-Jarvis-Request": "1"
        })
        self.assertEqual(result["status"], 204)

    def test_cross_origin_rejected(self):
        result = self.request(headers={
            "Origin": "http://evil.example"
        })
        self.assertEqual(result["status"], 403)

    def test_matching_origin_allowed(self):
        result = self.request(headers={
            "Origin": "http://127.0.0.1:8765"
        })
        self.assertEqual(result["status"], 204)

    def test_non_loopback_host_rejected(self):
        result = self.request(headers={"Host": "evil.example"})
        self.assertEqual(result["status"], 403)

    def test_api_post_with_cross_origin_and_header_rejected(self):
        result = self.request(method="POST", headers={
            "Origin": "http://evil.example",
            "X-Jarvis-Request": "1",
        })
        self.assertEqual(result["status"], 403)


if __name__ == "__main__":
    unittest.main()
'''

Path("app/local_security.py").write_text(middleware.lstrip(), encoding="utf-8")
Path("tests/test_local_security.py").write_text(tests.lstrip(), encoding="utf-8")

source = source.replace(anchor, anchor + "\n\n" + imp, 1)
source = source.replace(
    app_anchor,
    app_anchor + "\napp.add_middleware(LocalBrowserSecurityMiddleware)",
    1,
)
page = page.replace(old_helper, new_helper, 1)

main.write_text(source, encoding="utf-8")
html.write_text(page, encoding="utf-8")

print("PATCH=APPLIED")
for p in (main, html, Path("app/local_security.py"),
          Path("tests/test_local_security.py")):
    print("SHA256", hashlib.sha256(p.read_bytes()).hexdigest(), p)
