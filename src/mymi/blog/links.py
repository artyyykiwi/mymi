"""Finds out where links lead, and which ones lead nowhere."""

from collections.abc import Iterable, Mapping
import datetime as dt
import pathlib
import posixpath
import re
from typing import Final, Literal
import urllib.parse

from mymi import errors
from mymi import models
from mymi.blog import header
from mymi.blog import settings

_PAGES: Final = (
    "/",
    "/feed.xml",
    "/health",
    "/robots.txt",
    "/search",
    "/sitemap.xml",
)
_POST: Final = re.compile(r"(?:/og)?(/[^/.]+)(?:\.md|\.png)?")
"""The address of a post, of its Markdown or of its picture."""
_FOOTNOTE: Final = re.compile(r"fn(ref)?\d+(:\d+)?")

type _Fault = tuple[Literal["error", "warning"], str]


class Known:
    """The pages, posts and files that a link can lead to."""

    def __init__(
        self,
        root: pathlib.Path,
        parts: Mapping[str, header.Parts],
        addresses: Mapping[str, str],
        redirects: Iterable[str],
    ) -> None:
        """Collects all addresses.

        Args:
            root: The folder of the blog.
            parts: All posts, by the name of their file.
            addresses: The name of the file for every address.
            redirects: Old addresses that still work.
        """
        self._static = root / settings.STATIC
        self._files = {
            name: part.header.slug if part.header else pathlib.Path(name).stem
            for name, part in parts.items()
        }
        self._pages = {
            *_PAGES,
            *(urllib.parse.unquote(old).rstrip("/") for old in redirects),
            *(f"/{slug}" for slug in addresses),
            *(f"/{slug}.md" for slug in addresses),
            *(f"/og/{slug}.png" for slug in (*addresses, "index")),
            *(
                f"/tags/{tag}"
                for part in parts.values()
                if part.header and not part.header.draft
                for tag in part.header.tags
            ),
        }
        self._suggestions = [
            *(f"/{slug}" for slug in addresses),
            *self._files,
        ]

    def find(self, path: str, folder: str = "") -> str:
        """Returns the address of a page or a file.

        Args:
            path: What the link says.
            folder: The folder of the post with the link, in `posts/`.

        Raises:
            errors.MistakeError: There is no such page or file.
        """
        address = self._find(path, folder)
        if address is None:
            close = errors.closest(path, self._suggestions)
            hint = f". Did you mean '{close}'?" if close else ""
            raise errors.MistakeError(f"this link goes nowhere: {path}{hint}")
        return address

    def _find(self, path: str, folder: str) -> str | None:
        if path.startswith("/files/"):
            return path if self._has_file(path[7:]) else None
        if path.startswith("/"):
            # The server doesn't mind a slash at the end.
            page = path.rstrip("/") or "/"
            return page if page in self._pages else None
        beside = posixpath.normpath(posixpath.join(folder, path))
        if beside in self._files:
            return f"/{self._files[beside]}"
        # The folder of a post is not a part of its address, so a link
        # may leave it out.
        name = posixpath.basename(path)
        for file, slug in self._files.items():
            if posixpath.basename(file) == name:
                return f"/{slug}"
        if self._has_file(path):
            return f"/files/{path}"
        return f"/{path}" if f"/{path}" in self._pages else None

    def find_picture(self, path: str) -> str:
        """Returns the address of a file in `static/`.

        Raises:
            errors.MistakeError: There is no such file.
        """
        name = path.removeprefix("/files/")
        if self._has_file(name):
            return f"/files/{name}"
        files = [
            path.relative_to(self._static).as_posix()
            for path in self._static.rglob("*")
            if path.is_file()
        ]
        close = errors.closest(name, files)
        hint = f". Did you mean '{close}'?" if close else ""
        raise errors.MistakeError(
            f"there is no picture {name} in {settings.STATIC}/{hint}"
        )

    def _has_file(self, name: str) -> bool:
        try:
            path = (self._static / name).resolve()
            return path.is_file() and path.is_relative_to(
                self._static.resolve()
            )
        except (OSError, RuntimeError, ValueError):
            return False


class Places:
    """Finds what the links and pictures of one post lead to."""

    def __init__(self, known: Known, name: str = "") -> None:
        """Remembers the name of the post, such as `more/ping.md`."""
        self._known = known
        self._folder = posixpath.dirname(name)

    def link(self, target: str) -> str:
        """Returns the address that a link gets on the page.

        Raises:
            errors.MistakeError: It leads nowhere.
        """
        parts = _split(target)
        if parts.scheme or parts.netloc or not parts.path:
            return target
        path = self._known.find(urllib.parse.unquote(parts.path), self._folder)
        return parts._replace(path=urllib.parse.quote(path)).geturl()

    def picture(self, target: str) -> str:
        """Returns the address that a picture gets on the page.

        Raises:
            errors.MistakeError: Browsers would not show it.
        """
        parts = _split(target)
        if parts.scheme == "http":
            raise errors.MistakeError(
                "pictures from other sites need https, or browsers don't "
                f"show them: {target}"
            )
        if parts.scheme or parts.netloc:
            return target
        path = self._known.find_picture(urllib.parse.unquote(parts.path))
        return urllib.parse.quote(path)


def _split(address: str) -> urllib.parse.SplitResult:
    try:
        parts = urllib.parse.urlsplit(address)
        # Markdown turns the brackets of a broken name into %5B.
        urllib.parse.urlsplit(f"//{urllib.parse.unquote(parts.netloc)}")
    except ValueError:
        text = urllib.parse.unquote(address)
        raise errors.MistakeError(
            f"this address can't be read: {text}"
        ) from None
    return parts


def check(
    posts: Iterable[models.Post], now: dt.datetime
) -> list[models.Problem]:
    """Checks the links between posts, once all of them are known."""
    goals = {post.address: post for post in posts}
    problems = []
    for post in goals.values():
        for link in post.document.links:
            if fault := _find_fault(link.href, goals, now, post):
                kind, text = fault
                problems.append(
                    models.Problem(post.file, link.line, kind, text)
                )
    return problems


def check_settings(
    root: pathlib.Path,
    config: settings.Settings,
    known: Known,
    posts: Iterable[models.Post],
    now: dt.datetime,
) -> list[models.Problem]:
    """Checks the links and the redirects in `mymi.toml`."""
    goals = {post.address: post for post in posts}
    faults: dict[str, _Fault] = {}
    for target in (
        *(link.url for link in config.links),
        *config.redirects.values(),
    ):
        try:
            fault = _find_fault(Places(known).link(target), goals, now)
        except errors.MistakeError as error:
            fault = "error", str(error)
        if fault:
            faults[target] = fault
    for old in config.redirects:
        seen = []
        new = old
        while new in config.redirects and new not in seen:
            seen.append(new)
            new = config.redirects[new]
        if new == old:
            faults[old] = "error", f"this redirect leads back to {old}"
    return [
        models.Problem(
            settings.FILE_NAME, settings.find_address(root, name), kind, text
        )
        for name, (kind, text) in faults.items()
    ]


def _find_fault(
    href: str,
    goals: Mapping[str, models.Post],
    now: dt.datetime,
    source: models.Post | None = None,
) -> _Fault | None:
    """Says why a link to a post doesn't work, if it doesn't.

    Args:
        href: The address on the page.
        goals: All posts, by their address.
        now: Links to posts that appear later are warnings.
        source: The post with the link. A draft may link to drafts.
    """
    path, _, fragment = href.partition("#")
    path = urllib.parse.unquote(path.partition("?")[0])
    fragment = urllib.parse.unquote(fragment)
    match = _POST.fullmatch(path)
    goal = goals.get(match[1]) if match else None
    if not path:
        goal = source
    if goal is None:
        return None
    if goal.header.draft and not (source and source.header.draft):
        return "error", f"this link goes to a draft: {goal.file}"
    if goal.header.date > max(now, source.header.date if source else now):
        return "warning", (
            f"this link goes nowhere until {goal.file} appears on "
            f"{goal.header.date:%Y-%m-%d}"
        )
    parts = [heading.id for heading in goal.document.headings]
    others = ("", "top", *goal.document.anchors)
    if fragment in (*parts, *others) or _FOOTNOTE.fullmatch(fragment):
        return None
    close = errors.closest(fragment, parts)
    hint = f". Did you mean '#{close}'?" if close else ""
    return "error", f"{goal.file} has no part #{fragment}{hint}"
