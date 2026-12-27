"""What every answer gets on its way out: safety, caching, compression.

It is around the whole application, because error pages and files don't
pass through the hooks of Litestar.
"""

import functools
import gzip
import hashlib
import re
from typing import Any, Final

from litestar import datastructures
from litestar import enums
from litestar import types

_POLICY: Final = (
    "default-src 'none'; "
    "script-src 'self'; "
    "style-src 'self'; "
    # KaTeX places signs with `style="..."`.
    "style-src-attr 'unsafe-inline'; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "form-action 'self'; "
    "img-src 'self' https: data:; "
    "media-src 'self' https:; "
    "base-uri 'none'; "
    "frame-ancestors 'none'"
)
_SAFETY: Final = {
    "Content-Security-Policy": _POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}

_TEXT: Final = re.compile(
    r"text/(?!event-stream)|application/(javascript|json|atom\+xml|xml)|"
    r"image/svg\+xml"
)
_GZIP: Final = re.compile(r"(gzip|\*)(?!\s*;\s*q=0(\.0*)?\s*(,|$))")
ONLY_HEADERS: Final = "mymi.only_headers"
"""Is in the scope of a request that wants no text."""

_SMALL: Final = 500
"""Bytes that are not worth compressing."""


class Delivery:
    """An application that finishes the answers of another one."""

    def __init__(self, app: types.ASGIApp) -> None:
        """Wraps an application."""
        self._app = app

    async def __call__(
        self, scope: types.Scope, receive: types.Receive, send: types.Send
    ) -> None:
        """Answers a request like the application, and finishes it."""
        if scope["type"] != enums.ScopeType.HTTP:
            await self._app(scope, receive, send)
            return
        answer = _Answer(scope, send)
        if scope["method"] == "HEAD":
            # Routes only know GET. The answer keeps the text back.
            inner: Any = {**scope, "method": "GET", ONLY_HEADERS: True}
            await self._app(inner, receive, answer.send)
        else:
            await self._app(scope, receive, answer.send)


class _Answer:
    """Holds an answer back until its headers can be finished.

    Texts are collected, so that they can be compared and compressed.
    Large files and streams go through piece by piece.
    """

    def __init__(self, scope: types.HTTPScope, send: types.Send) -> None:
        asked = datastructures.Headers.from_scope(scope)
        self._known = asked.get("if-none-match", "")
        self._gzip = bool(_GZIP.search(asked.get("accept-encoding", "")))
        self._silent = scope["method"] == "HEAD"
        self._send = send
        self._start: Any = None
        self._body = b""
        self._open = False

    async def send(self, message: types.Message) -> None:
        """Takes the next part of the answer."""
        if message["type"] == "http.response.start":
            self._start = message
            return
        if message["type"] != "http.response.body":
            await self._send(message)
            return
        if self._open:
            if not self._silent:
                await self._send(message)
            return
        self._body += message["body"]
        headers = datastructures.MutableScopeHeaders(self._start)
        is_text = bool(_TEXT.match(headers.get("content-type", "")))
        more = message["more_body"]
        if more and is_text:
            return
        self._finish(headers, is_text=is_text, is_whole=not more)
        self._open = True
        await self._send(self._start)
        await self._send(
            {
                "type": "http.response.body",
                "body": b"" if self._silent else self._body,
                "more_body": more and not self._silent,
            }
        )

    def _finish(
        self,
        headers: datastructures.MutableScopeHeaders,
        *,
        is_text: bool,
        is_whole: bool,
    ) -> None:
        for name, value in _SAFETY.items():
            headers[name] = value
        headers.setdefault("Cache-Control", "no-cache")
        if is_text:
            headers.add("Vary", "Accept-Encoding")
        if self._start["status"] == 200:  # noqa: PLR2004 - it is "ok".
            tag = headers.get("etag", "").strip('"')
            if not tag and is_whole:
                tag = hashlib.sha256(self._body).hexdigest()[:20]
            if tag:
                # It is "weak", because it is the same with compression.
                headers["ETag"] = f'W/"{tag}"'
                if _is_known(tag, self._known):
                    self._leave_out(headers)
                    return
        if not is_whole:
            return
        if is_text and self._gzip and len(self._body) > _SMALL:
            self._body = _compress(self._body)
            headers["Content-Encoding"] = "gzip"
        headers["Content-Length"] = str(len(self._body))

    def _leave_out(self, headers: datastructures.MutableScopeHeaders) -> None:
        """Says that the browser has it already, and nothing else."""
        self._start["status"] = 304
        self._silent = True
        for name in ("content-type", "content-length", "content-disposition"):
            if name in headers:
                del headers[name]


def _is_known(tag: str, known: str) -> bool:
    tags = [part.strip().removeprefix("W/") for part in known.split(",")]
    return f'"{tag}"' in tags or known.strip() == "*"


# Most visitors want the same few pages and files.
@functools.lru_cache(maxsize=64)
def _compress(body: bytes) -> bytes:
    return gzip.compress(body, 6, mtime=0)
