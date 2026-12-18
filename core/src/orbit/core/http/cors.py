"""CORS allowance for the desktop webview origins (prompt 13-02).

The web UI is served by the Core itself: same origin, no CORS. The Tauri
desktop client loads the *same* build from its custom-protocol origin
(``tauri://localhost`` on Linux/macOS, ``http://tauri.localhost`` on Windows)
and talks to the loopback Core, so the webview applies the browser CORS
policy to HTTP requests. The Core must therefore explicitly allow these
origins.

The allowance is deliberately narrow:

- an exact origin allowlist, never ``*``;
- only the headers the shared UI sends (``Authorization``, ``Content-Type``,
  ``Accept``) and the standard methods;
- it **does not weaken authentication**: the loopback token is still required
  on every actual request (API-AUTH-001, DEC-V23). Preflight requests are
  answered without a token because browsers never attach credentials to them
  and they carry no data.

The WebSocket handshake is not subject to CORS; the events channel keeps its
``?token=`` credential (OQ-05).
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

#: Exact origins of the Tauri 2 webviews, plus the Vite dev server used when
#: the desktop shell is developed against `npm run dev` (port 1420).
ALLOWED_ORIGINS: frozenset[str] = frozenset(
    {
        "tauri://localhost",
        "http://tauri.localhost",
        "https://tauri.localhost",
        "http://localhost:1420",
        "http://127.0.0.1:1420",
    }
)

ALLOWED_METHODS = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
ALLOWED_HEADERS = "Authorization, Content-Type, Accept"
MAX_AGE_SECONDS = "600"


class TauriCorsMiddleware(BaseHTTPMiddleware):
    """Echo the CORS headers for the allowed webview origins only."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        origin = request.headers.get("origin")
        allowed = origin is not None and origin in ALLOWED_ORIGINS
        preflight = (
            allowed
            and request.method == "OPTIONS"
            and request.headers.get("access-control-request-method") is not None
        )
        if preflight:
            response = Response(status_code=204)
            response.headers["Access-Control-Allow-Methods"] = ALLOWED_METHODS
            response.headers["Access-Control-Allow-Headers"] = ALLOWED_HEADERS
            response.headers["Access-Control-Max-Age"] = MAX_AGE_SECONDS
        else:
            response = await call_next(request)
        if allowed and origin is not None:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
        return response
