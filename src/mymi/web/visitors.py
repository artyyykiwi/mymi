"""Counts visitors, for a blog that shows them their number.

This is the only thing that mymi writes while it runs, and only if the
setting `visitors` is on. A visitor keeps the number in a cookie, so
that nobody is counted twice. Nothing else about them is kept.
"""

from collections.abc import Mapping
import logging
import pathlib
import re
import sqlite3
import threading
import time
from typing import Any, Final

import litestar
from litestar import datastructures

from mymi import errors
from mymi.web import delivery

FOLDER_VARIABLE: Final = "MYMI_STATE"
"""The environment variable that names the folder for the number."""

FILE_NAME: Final = "visitors.sqlite3"
_IN_MEMORY: Final = ":memory:"
_SET_UP: Final = (
    # With these, a new number doesn't have to wait for the disk.
    "PRAGMA journal_mode = WAL",
    "PRAGMA synchronous = NORMAL",
    (
        "CREATE TABLE IF NOT EXISTS visitors"
        " (id INTEGER PRIMARY KEY CHECK (id = 1), last INTEGER)"
    ),
    # This writes too. So a mistake is found at the start.
    (
        "INSERT INTO visitors VALUES (1, 0)"
        " ON CONFLICT (id) DO UPDATE SET last = last"
    ),
)
_WAIT_AT_START: Final = 5
_WAIT_FOR_PAGE: Final = 0.2
"""Seconds. Nobody else gets a page in this time, so it is short."""

_COOKIE: Final = "visitor"
_ONE_YEAR: Final = 365 * 24 * 60 * 60
_NUMBER: Final = re.compile(r"[1-9][0-9]{0,14}")
_ROBOT: Final = re.compile(
    # Cubot is a phone.
    r"(?<!cu)bot\b|crawl|spider|slurp|preview|monitor|headless"
    r"|facebookexternalhit",
    re.IGNORECASE,
)
_LOGGER: Final = logging.getLogger("mymi")


class Counter:
    """Gives numbers to visitors, and remembers the last one.

    Several processes can use the same file.
    """

    def __init__(self, path: pathlib.Path | None = None) -> None:
        """Opens the file with the number, or starts one.

        Args:
            path: The file. Without it, the number is forgotten at the
                end.

        Raises:
            errors.BlogError: The file can't be written to.
        """
        # Threads take turns, because the connection is only one.
        self._lock = threading.Lock()
        try:
            self._file = _open(path or _IN_MEMORY)
        except sqlite3.Error as error:
            raise errors.BlogError(
                f"'visitors' is on, but the number can't be saved in {path}: "
                f"{error}. Set {FOLDER_VARIABLE} to a folder that mymi can "
                "write to"
            ) from error

    def add(self) -> int:
        """Counts one more visitor, and returns their number."""
        return self._ask("UPDATE visitors SET last = last + 1 RETURNING last")

    def last(self) -> int:
        """Returns the number of the newest visitor."""
        return self._ask("SELECT last FROM visitors")

    def close(self) -> None:
        """Closes the file."""
        self._file.close()

    def _ask(self, command: str) -> int:
        with self._lock:
            [(number,)] = self._file.execute(command).fetchall()
        return int(number)


def _open(path: pathlib.Path | str) -> sqlite3.Connection:
    """Opens the file. Another process may be about to start it too."""
    file = sqlite3.connect(
        path,
        timeout=_WAIT_FOR_PAGE,
        isolation_level=None,
        check_same_thread=False,
    )
    end = time.monotonic() + _WAIT_AT_START
    while True:
        try:
            for command in _SET_UP:
                file.execute(command)
        except sqlite3.Error as error:
            # The higher bits have details.
            code = getattr(error, "sqlite_errorcode", 0) & 0xFF
            if code != sqlite3.SQLITE_BUSY or time.monotonic() > end:
                file.close()
                raise
            time.sleep(0.05)
        else:
            return file


class Visit:
    """One request, by somebody who may have a number already."""

    def __init__(
        self,
        request: litestar.Request[Any, Any, Any],
        counter: Counter,
        *,
        secure: bool,
    ) -> None:
        """Prepares a visit. Nobody is counted before a page needs it.

        Args:
            request: What the visitor asked for.
            counter: Knows the numbers.
            secure: Whether the cookie is for https only.
        """
        self._request = request
        self._counter = counter
        self._secure = secure
        self._asked = False
        self._number: int | None = None

    def number(self) -> int | None:
        """Returns the number of the visitor, and counts a new one.

        Programs have none: a visitor uses a browser, which asks for
        HTML by its name.
        """
        headers = self._request.headers
        if (
            delivery.ONLY_HEADERS in self._request.scope
            or "text/html" not in headers.get("accept", "")
            or _ROBOT.search(headers.get("user-agent", ""))
            # Some programs say that they are a browser. But over https,
            # every browser sends this too.
            or (self._secure and "sec-fetch-mode" not in headers)
        ):
            return None
        self._asked = True
        known = self._request.cookies.get(_COOKIE, "")
        try:
            # A number that wasn't given out yet is from somewhere else.
            if _NUMBER.fullmatch(known) and int(known) <= self._counter.last():
                self._number = int(known)
            if self._number is None:
                self._number = self._counter.add()
        except sqlite3.Error:
            # A page is more important than the number on it.
            _LOGGER.exception("counting a visitor broke")
        return self._number

    def finish(self, answer: litestar.Response[str]) -> None:
        """Lets the browser remember the number, for one more year."""
        if self._asked:
            # The page is for one visitor, and not for a shared cache.
            answer.headers["Cache-Control"] = "private, no-cache"
        if self._number is not None:
            answer.set_cookie(
                datastructures.Cookie(
                    key=_COOKIE,
                    value=str(self._number),
                    max_age=_ONE_YEAR,
                    httponly=True,
                    samesite="lax",
                    secure=self._secure,
                )
            )


def find_file(root: pathlib.Path, environ: Mapping[str, str]) -> pathlib.Path:
    """Returns where the number is saved.

    Args:
        root: The folder of the blog, which is the place if the
            environment names no other folder.
        environ: The environment variables.
    """
    return pathlib.Path(environ.get(FOLDER_VARIABLE) or root) / FILE_NAME
