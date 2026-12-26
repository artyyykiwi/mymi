"""Finds the posts of a blog, and decides which ones are visible."""

from collections.abc import Callable, Iterable, Mapping
import datetime as dt
import pathlib
import posixpath
from typing import Final
import urllib.parse

from mymi import errors
from mymi import models
from mymi.blog import header
from mymi.blog import search
from mymi.render import markdown

_PAGES: Final = (
    "/",
    "/feed.xml",
    "/health",
    "/robots.txt",
    "/search",
    "/sitemap.xml",
)

type Read = Callable[[str, int, str, markdown.Places], models.Document]
"""Turns the text of a post into HTML. See `markdown.Markdown.read`."""


class Library:
    """All posts of a blog, and the mistakes that were found in them."""

    def __init__(
        self,
        posts: Iterable[models.Post] = (),
        problems: Iterable[models.Problem] = (),
        *,
        everything: bool = False,
    ) -> None:
        """Sorts the posts, newest first.

        Args:
            posts: The posts without mistakes in their settings.
            problems: All mistakes.
            everything: Shows drafts and scheduled posts too.
        """
        self.problems = tuple(sorted(problems))
        self._everything = everything
        self._posts = tuple(
            sorted(
                sorted(posts, key=lambda post: post.file),
                key=lambda post: post.header.date,
                reverse=True,
            )
        )
        self._index = search.Index(self._posts)

    def visible(self, now: dt.datetime) -> tuple[models.Post, ...]:
        """Returns the posts that may be seen now, newest first.

        This and `search` are the only ways to get posts. So no page can
        show a draft by accident.
        """
        return tuple(post for post in self._posts if self._shows(post, now))

    def search(self, query: str, now: dt.datetime) -> list[search.Match]:
        """Finds words in the posts that may be seen now, best first."""
        return [
            match
            for match in self._index.find(query)
            if self._shows(match.post, now)
        ]

    def _shows(self, post: models.Post, now: dt.datetime) -> bool:
        live = not post.header.draft and post.header.date <= now
        return live or self._everything

    def count(self, now: dt.datetime) -> tuple[int, int, int]:
        """Counts live posts, drafts and scheduled posts."""
        drafts = sum(post.header.draft for post in self._posts)
        later = sum(
            not post.header.draft and post.header.date > now
            for post in self._posts
        )
        return len(self._posts) - drafts - later, drafts, later


def read(  # noqa: PLR0913 - everything that a post depends on.
    root: pathlib.Path,
    *,
    site: str,
    timezone: dt.tzinfo,
    redirects: Iterable[str],
    render: Read,
    now: dt.datetime,
    everything: bool = False,
) -> Library:
    """Reads all posts of a blog.

    Args:
        root: The folder of the blog.
        site: The address of the blog.
        timezone: The time zone of dates that don't have one.
        redirects: Old addresses that still work.
        render: Turns Markdown into HTML.
        now: Links to posts that appear later are warnings.
        everything: Shows drafts and scheduled posts too.
    """
    folder = root / "posts"
    problems: list[models.Problem] = []
    parts: dict[str, header.Parts] = {}
    for path in sorted(folder.rglob("*.md")):
        name = path.relative_to(folder).as_posix()
        if any(part.startswith(".") for part in name.split("/")):
            continue
        file = f"posts/{name}"
        try:
            text = path.read_text("utf-8-sig")
        except (OSError, UnicodeDecodeError) as error:
            reason = getattr(error, "strerror", None) or "it is not UTF-8"
            problems.append(
                models.Problem(
                    file, 1, "error", f"this can't be read: {reason}"
                )
            )
            continue
        parts[name] = header.split(text, file, path.stem, timezone)
        problems.extend(parts[name].problems)
    addresses = _collect_addresses(parts, problems)
    known = _Known(root, parts, addresses, frozenset(redirects))
    found = []
    for name, part in parts.items():
        slug = part.header.slug if part.header else pathlib.Path(name).stem
        document = render(
            part.body, part.first_line, f"{site}/{slug}", _Places(known, name)
        )
        problems.extend(
            models.Problem(f"posts/{name}", line, kind, text)
            for line, kind, text in document.problems
        )
        # A post whose address is taken is not in the list of addresses.
        if part.header and addresses.get(part.header.slug) == name:
            found.append(
                models.Post(
                    file=f"posts/{name}",
                    header=part.header,
                    source=part.body.strip() + "\n",
                    document=document,
                )
            )
    problems.extend(_check_links(found, now))
    return Library(found, problems, everything=everything)


def _collect_addresses(
    parts: Mapping[str, header.Parts], problems: list[models.Problem]
) -> dict[str, str]:
    """Returns the file name for every address."""
    addresses: dict[str, str] = {}
    for name, part in parts.items():
        if not part.header:
            continue
        slug = part.header.slug
        if slug in addresses:
            problems.append(
                models.Problem(
                    f"posts/{name}",
                    1,
                    "error",
                    f"posts/{addresses[slug]} has the address /{slug} too. "
                    "Set another 'slug' in one of them",
                )
            )
        else:
            addresses[slug] = name
    return addresses


class _Known:
    """What links can lead to."""

    def __init__(
        self,
        root: pathlib.Path,
        parts: Mapping[str, header.Parts],
        addresses: Mapping[str, str],
        redirects: frozenset[str],
    ) -> None:
        self.static = root / "static"
        self.files = {
            name: part.header.slug if part.header else pathlib.Path(name).stem
            for name, part in parts.items()
        }
        self.suggestions = [*(f"/{slug}" for slug in addresses), *self.files]
        self.pages = {
            *_PAGES,
            *redirects,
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

    def has_file(self, name: str) -> bool:
        """Says whether a file is in `static/`."""
        try:
            path = (self.static / name).resolve()
            return path.is_file() and path.is_relative_to(
                self.static.resolve()
            )
        except (OSError, RuntimeError, ValueError):
            return False

    def list_files(self) -> list[str]:
        """Lists the files in `static/`."""
        return [
            path.relative_to(self.static).as_posix()
            for path in self.static.rglob("*")
            if path.is_file()
        ]


class _Places:
    """Finds what the links of one post lead to."""

    def __init__(self, known: _Known, name: str) -> None:
        self._known = known
        self._folder = posixpath.dirname(name)

    def link(self, target: str) -> str:
        parts = urllib.parse.urlsplit(target)
        if parts.scheme or parts.netloc or not parts.path:
            return urllib.parse.quote(target, safe="/:?#[]@!$&'()*+,;=%~")
        path = self._find(parts.path)
        if path is None:
            close = errors.closest(parts.path, self._known.suggestions)
            hint = f". Did you mean '{close}'?" if close else ""
            raise errors.MistakeError(
                f"this link goes nowhere: {target}{hint}"
            )
        return urllib.parse.urlunsplit(
            ("", "", urllib.parse.quote(path), parts.query, parts.fragment)
        )

    def _find(self, path: str) -> str | None:
        """Returns the address of a page or a file, if there is one."""
        if path.startswith("/files/"):
            return path if self._known.has_file(path[7:]) else None
        if path.startswith("/"):
            return path if path in self._known.pages else None
        beside = posixpath.normpath(posixpath.join(self._folder, path))
        if beside in self._known.files:
            return f"/{self._known.files[beside]}"
        # The folder of a post is not a part of its address, so a link
        # may leave it out.
        name = posixpath.basename(path)
        for file, slug in self._known.files.items():
            if posixpath.basename(file) == name:
                return f"/{slug}"
        if self._known.has_file(path):
            return f"/files/{path}"
        return f"/{path}" if f"/{path}" in self._known.pages else None

    def picture(self, target: str) -> str:
        parts = urllib.parse.urlsplit(target)
        if parts.scheme == "http":
            raise errors.MistakeError(
                "pictures from other sites need https, or browsers don't "
                f"show them: {target}"
            )
        if parts.scheme or parts.netloc:
            return urllib.parse.quote(target, safe="/:?#[]@!$&'()*+,;=%~")
        name = parts.path.removeprefix("/files/")
        if not self._known.has_file(name):
            close = errors.closest(name, self._known.list_files())
            hint = f". Did you mean '{close}'?" if close else ""
            raise errors.MistakeError(
                f"there is no picture {name} in static/{hint}"
            )
        return f"/files/{urllib.parse.quote(name)}"


def _check_links(
    found: Iterable[models.Post], now: dt.datetime
) -> list[models.Problem]:
    """Checks links between posts, once all of them are known."""
    posts = {urllib.parse.quote(post.address): post for post in found}
    problems = []
    for post in posts.values():
        for link in post.document.links:
            path, _, fragment = link.href.partition("#")
            goal = posts.get(path) if path else post
            if goal is None or link.href.startswith("#fn"):
                continue
            ids = [heading.id for heading in goal.document.headings]
            fragment = urllib.parse.unquote(fragment)
            kind: str = "error"
            if goal.header.draft and not post.header.draft:
                text = f"this link goes to a draft: {goal.file}"
            elif goal.header.date > max(now, post.header.date):
                kind = "warning"
                text = (
                    f"this link goes nowhere until {goal.file} appears on "
                    f"{goal.header.date:%Y-%m-%d}"
                )
            elif fragment and fragment not in ids:
                close = errors.closest(fragment, ids)
                hint = f". Did you mean '#{close}'?" if close else ""
                text = f"{goal.file} has no part #{fragment}{hint}"
            else:
                continue
            problems.append(
                models.Problem(
                    post.file,
                    link.line,
                    "error" if kind == "error" else "warning",
                    text,
                )
            )
    return problems
