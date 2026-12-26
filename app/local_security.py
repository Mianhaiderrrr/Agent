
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
