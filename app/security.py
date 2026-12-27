"""Checks and headers for every request, before any route runs."""

from time import monotonic

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

MAX_BODY = 64 * 1024
LARGER = {"/api/voice/listen": 512 * 1024}  # 15 seconds of sound
REQUESTS_PER_MINUTE = 600  # from one address. Sign-in, chat and token routes have tighter limits of their own
USER_REQUESTS_PER_MINUTE = 240  # from one user, guest or not, on the site or over MCP, from any address

# Only our own scripts run, so text that slips into a page as HTML still cannot do anything.
PAGE_POLICY = (
    "default-src 'none'; script-src 'self'; connect-src 'self'; img-src 'self' data:; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
DOCS_POLICY = "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"  # the /docs page loads its own scripts
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), payment=(), microphone=(self)",
}


class Shield:
    def __init__(self, app):
        self.app = app
        # shortcut: counted per server instance, so the true limit grows with instances. Move to the database or
        # Vercel's firewall if one address ever needs a hard limit.
        self.minute, self.counts = 0, {}

    def refuse(self, scope, headers: Headers) -> tuple[int, str] | None:
        ip = headers.get("x-real-ip") or (scope.get("client") or ["?"])[0]
        if (minute := int(monotonic() // 60)) != self.minute:
            self.minute, self.counts = minute, {}
        for who, most in ((ip, REQUESTS_PER_MINUTE), (headers.get("authorization") or headers.get("cookie"), USER_REQUESTS_PER_MINUTE)):
            if who:
                self.counts[who] = self.counts.get(who, 0) + 1
                if self.counts[who] > most:
                    return 429, "Too many requests, try again in a minute"
        length = headers.get("content-length", "0")
        if not length.isdigit() or int(length) > LARGER.get(scope["path"], MAX_BODY):
            return 413, "That request is too large"
        # Another site must not act through a visitor's session cookie. SameSite already stops this in new browsers.
        changes = scope["method"] not in ("GET", "HEAD", "OPTIONS")
        if changes and "cookie" in headers and headers.get("sec-fetch-site") in ("cross-site", "same-site"):
            return 403, "Requests from other sites are not allowed"
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path, size = scope["path"], 0

        async def limited():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            return message if size <= LARGER.get(path, MAX_BODY) else {"type": "http.disconnect"}  # a body that hid its length

        async def protected(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(HEADERS)
                headers["Content-Security-Policy"] = DOCS_POLICY if path in ("/docs", "/redoc") else PAGE_POLICY
                if path.startswith(("/api", "/mcp")):
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        if refusal := self.refuse(scope, Headers(scope=scope)):
            status, text = refusal
            return await JSONResponse({"code": "REFUSED", "message": text}, status)(scope, receive, protected)
        await self.app(scope, limited, protected)
