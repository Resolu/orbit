"""Native ``http.fetch`` tool (prompt 06-02, arch. 14 §6, DEC-V27).

One bounded, ``effectful`` (audited) outgoing-request tool — **not** a
generic proxy. The contract is fixed (OQ-09: any widening is a scope
change, not an implementation detail):

- **schemes**: ``http``/``https`` only; URLs carrying credentials
  (``user:pass@host``) are refused;
- **methods**: the six common verbs, nothing else;
- **headers**: at most 20, each value at most 8 KiB, hop-by-hop and
  routing headers refused (``Host``, ``Content-Length``,
  ``Transfer-Encoding``, ``Connection``, ``Proxy-*``);
- **body**: at most 256 KiB of text (the payload quota of the kind bounds
  the whole invocation anyway);
- **timeout**: caller-bounded between 0.1 s and 30 s, default 10 s;
- **redirects**: at most 3, each hop re-validated (scheme and
  credentials);
- **response**: at most 1 MiB read; the answer reports truncation and
  never reads more;
- **proxies**: environment proxies are ignored (a fixed
  ``ProxyHandler({})``), so the process environment cannot silently
  reroute the traffic.

Transport: the stdlib ``urllib.request`` (no new dependency, TLS
verification is the Python default). DNS resolution and the TCP
connection stay those of the host — the tool bounds its own behavior,
not the network stack; a subclassed deployment may still be behind a
transparent proxy (honest limit, arch. 17 §1).
"""

from __future__ import annotations

import socket
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any

from orbit.core.tools.native.spec import NativeTool
from orbit.sdk.errors import ToolError, ValidationFailed
from orbit.sdk.tools import ToolDefinition

__all__ = ["HTTP_TIMEOUT_BOUNDS", "build_http_tools"]

#: Bounded handler timeout of ``http.fetch`` (seconds).
HTTP_TIMEOUT_BOUNDS = (0.1, 30.0)

_DEFAULT_TIMEOUT_SECONDS = 10.0
_MAX_URL_LENGTH = 2048
_ALLOWED_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"})
_MAX_HEADERS = 20
_MAX_HEADER_VALUE_BYTES = 8192
_MAX_BODY_BYTES = 262_144
_MAX_RESPONSE_BYTES = 1_048_576
_MAX_REDIRECTS = 3
_MAX_RESPONSE_HEADERS = 50

#: Hop-by-hop and routing headers the caller may never forge (RFC 9110
#: plus the urllib-managed ones).
_FORBIDDEN_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "upgrade",
    }
)

_ALLOWED_SCHEMES = frozenset({"http", "https"})


def _validate_url(url: str) -> urllib.parse.ParseResult:
    if len(url) > _MAX_URL_LENGTH:
        raise ValidationFailed(f"The url argument exceeds the {_MAX_URL_LENGTH}-character limit")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise ValidationFailed(
            "The http.fetch tool only accepts http and https URLs "
            "(it is a bounded contract, not a generic proxy)"
        )
    if not parsed.netloc or not parsed.hostname:
        raise ValidationFailed("The url argument has no host")
    if parsed.username is not None or parsed.password is not None:
        raise ValidationFailed("The url argument must not carry credentials (user:pass@host)")
    return parsed


class _BoundedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect following capped at ``_MAX_REDIRECTS`` hops, each hop
    re-validated by the same URL policy."""

    max_redirections = _MAX_REDIRECTS

    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        _validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _bounded_opener() -> urllib.request.OpenerDirector:
    """An opener that ignores environment proxies and caps redirects."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _BoundedRedirectHandler,
    )


def _fetch(args: Mapping[str, Any]) -> dict[str, Any]:
    url = str(args["url"])
    _validate_url(url)
    method = str(args.get("method", "GET")).upper()
    if method not in _ALLOWED_METHODS:
        raise ValidationFailed(
            f"The method argument must be one of {sorted(_ALLOWED_METHODS)}, got {method!r}"
        )
    raw_headers = args.get("headers") or {}
    if not isinstance(raw_headers, Mapping):
        raise ValidationFailed("The headers argument must be an object of strings")
    if len(raw_headers) > _MAX_HEADERS:
        raise ValidationFailed(f"The headers argument exceeds the {_MAX_HEADERS}-header limit")
    headers: dict[str, str] = {}
    for name, value in raw_headers.items():
        normalised = str(name).strip().lower()
        if normalised in _FORBIDDEN_HEADERS:
            raise ValidationFailed(
                f"The header {normalised!r} is managed by the tool and cannot be set"
            )
        text_value = str(value)
        if len(text_value.encode("utf-8")) > _MAX_HEADER_VALUE_BYTES:
            raise ValidationFailed(
                f"The header {normalised!r} exceeds the {_MAX_HEADER_VALUE_BYTES}-byte limit"
            )
        headers[normalised] = text_value
    body = args.get("body")
    body_bytes: bytes | None = None
    if body is not None:
        if not isinstance(body, str):
            raise ValidationFailed("The body argument must be a string")
        body_bytes = body.encode("utf-8")
        if len(body_bytes) > _MAX_BODY_BYTES:
            raise ValidationFailed(f"The body argument exceeds the {_MAX_BODY_BYTES}-byte limit")
    timeout = float(args.get("timeout_seconds", _DEFAULT_TIMEOUT_SECONDS))
    low, high = HTTP_TIMEOUT_BOUNDS
    if not low <= timeout <= high:
        raise ValidationFailed(
            f"The timeout_seconds argument must be between {low} and {high} seconds"
        )
    request = urllib.request.Request(url, data=body_bytes, headers=headers, method=method)
    try:
        with _bounded_opener().open(request, timeout=timeout) as response:
            status = int(response.status)
            response_headers = dict(response.headers.items())
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as error:
        # A non-2xx/3xx status is an **answer**, not a tool failure: the
        # bounded body is returned with the status code. A 3xx escaping
        # here is the redirect cap firing (urllib raises it as an error
        # once ``max_redirections`` is exhausted) — surfaced as the
        # canonical tool failure instead of a misleading "final" 3xx.
        status = int(error.code)
        if 300 <= status < 400:
            raise ToolError(
                f"The request exceeded the redirect limit ({_MAX_REDIRECTS} hops maximum)"
            ) from error
        response_headers = dict(error.headers.items()) if error.headers is not None else {}
        try:
            raw = error.read(_MAX_RESPONSE_BYTES + 1)
        except (OSError, urllib.error.URLError) as read_error:
            raise ToolError(
                f"The HTTP error response of status {status} could not be read"
            ) from read_error
    except urllib.error.URLError as error:
        reason = error.reason
        if isinstance(reason, socket.timeout | TimeoutError):
            raise ToolError(f"The request to {url} timed out after {timeout} seconds") from error
        raise ToolError(f"The request to {url} failed: {reason}") from error
    except (OSError, ValueError) as error:
        raise ToolError(f"The request to {url} failed: {error}") from error
    truncated = len(raw) > _MAX_RESPONSE_BYTES
    selected_headers = {
        str(name).lower(): str(value)
        for name, value in list(response_headers.items())[:_MAX_RESPONSE_HEADERS]
    }
    return {
        "status": status,
        "headers": selected_headers,
        "body": raw[:_MAX_RESPONSE_BYTES].decode("utf-8", errors="replace"),
        "truncated": truncated,
    }


def build_http_tools() -> list[NativeTool]:
    """The native outgoing-HTTP tool of the virtual provider ``core``."""
    definition = ToolDefinition(
        name="http.fetch",
        version="1.0.0",
        description=(
            "Performs one bounded outgoing HTTP(S) request (http/https only, "
            "six standard methods, at most 3 redirects, response capped at "
            "1 MiB). Effectful: it reaches the network, so every invocation "
            "is audited and requires an explicit per-consumer activation."
        ),
        input_schema={
            "type": "object",
            "required": ["url"],
            "properties": {
                "url": {"type": "string", "minLength": 1, "maxLength": _MAX_URL_LENGTH},
                "method": {"enum": sorted(_ALLOWED_METHODS)},
                "headers": {
                    "type": "object",
                    "maxProperties": _MAX_HEADERS,
                    "additionalProperties": {"type": "string"},
                },
                "body": {"type": "string", "maxLength": _MAX_BODY_BYTES},
                "timeout_seconds": {
                    "type": "number",
                    "minimum": HTTP_TIMEOUT_BOUNDS[0],
                    "maximum": HTTP_TIMEOUT_BOUNDS[1],
                },
            },
            "additionalProperties": False,
        },
        output_schema={
            "type": "object",
            "required": ["status", "headers", "body", "truncated"],
            "properties": {
                "status": {"type": "integer", "minimum": 100, "maximum": 599},
                "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                "body": {"type": "string"},
                "truncated": {"type": "boolean"},
            },
        },
        idempotent=False,
        risk="effectful",
        audited=True,
        timeout_default=30.0,
    )
    return [NativeTool(definition, _fetch)]
