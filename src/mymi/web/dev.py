"""Keeps a blog up to date while somebody writes in it."""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
import logging
import pathlib
import re
import secrets
from typing import Final

import watchfiles

from mymi import errors
from mymi.web import site
from mymi.web import visitors

_LOGGER: Final = logging.getLogger("mymi")
FILTER: Final = watchfiles.DefaultFilter(
    ignore_entity_patterns=(
        *watchfiles.DefaultFilter.ignore_entity_patterns,
        # It changes with every visitor, and there are files next to it.
        f"^{re.escape(visitors.FILE_NAME)}",
    )
)


class Workshop:
    """A blog that is read again whenever one of its files changes."""

    def __init__(
        self,
        root: pathlib.Path,
        environ: Mapping[str, str],
        tell: Callable[[str], None],
    ) -> None:
        """Reads the blog for the first time.

        Args:
            root: The folder of the blog.
            environ: The environment variables.
            tell: Gets all mistakes as text, after every change.

        Raises:
            errors.BlogError: There is a mistake in the settings.
        """
        self._root = root
        self._environ = environ
        self._tell = tell
        self._changed = asyncio.Event()
        self._closed = asyncio.Event()
        self.blog = self._read()

    async def watch(self) -> None:
        """Reads the blog again after every change, until `close`."""
        # It would mention every single change.
        logging.getLogger("watchfiles").setLevel(logging.WARNING)
        async for _ in watchfiles.awatch(
            self._root, watch_filter=FILTER, stop_event=self._closed
        ):
            try:
                self.blog = await asyncio.to_thread(self._read)
            except errors.BlogError as error:
                # The pages stay as they were, and say what is wrong.
                self._tell(str(error))
                self.blog.preview = _preview((str(error),))
            except Exception:
                _LOGGER.exception("reading the blog broke")
                continue
            self._changed.set()
            self._changed = asyncio.Event()

    async def versions(self) -> AsyncIterator[str]:
        """Yields the version of the blog now and after each change."""
        while not self._closed.is_set():
            changed = self._changed
            if self.blog.preview:
                yield self.blog.preview.version
            await changed.wait()

    def close(self) -> None:
        """Ends `watch` and `versions`, so that the server can stop."""
        self._closed.set()
        self._changed.set()

    def _read(self) -> site.Site:
        blog = site.read(self._root, self._environ, everything=True)
        # The first one says that this is a preview, where some things
        # don't matter yet.
        blog.preview = _preview(())
        blog.preview = _preview(map(str, blog.problems))
        self._tell(blog.report())
        return blog


def _preview(problems: Iterable[str]) -> site.Preview:
    return site.Preview(version=secrets.token_hex(4), problems=tuple(problems))
