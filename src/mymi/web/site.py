"""One running blog: what it knows, and how it fills in templates."""

from collections.abc import Callable, Mapping, Sequence
import dataclasses
import datetime as dt
import pathlib
import re
from typing import Final
import urllib.parse

import jinja2
import markupsafe

from mymi import errors
from mymi import models
from mymi.blog import header
from mymi.blog import posts
from mymi.blog import settings
from mymi.render import colours
from mymi.render import diagrams
from mymi.render import latex
from mymi.render import letters
from mymi.render import markdown
from mymi.web import themes

_NUMBER: Final = re.compile(r"[0-9]{1,6}")
_THIS_COMPUTER: Final = ("localhost", "127.0.0.1", "::1")
_TEMPLATES: Final = pathlib.Path(__file__).parent / "templates"


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Listing:
    """Some posts of a longer list, and the way to the others."""

    posts: Sequence[models.Post]
    newer: str | None
    """The address of newer posts, if there are any."""
    older: str | None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Preview:
    """What pages show in addition while somebody is writing."""

    version: str
    """Another one after every change. Open pages compare it."""
    problems: tuple[str, ...]


class Site:
    """Holds everything that pages are made from."""

    def __init__(
        self,
        root: pathlib.Path,
        config: settings.Settings,
        library: posts.Library,
        clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    ) -> None:
        """Gets the templates ready.

        Args:
            root: The folder of the blog. Its own templates win.
            config: The settings.
            library: The posts.
            clock: Tells the time, which decides what is visible.
        """
        self.root = root
        self.config = config
        self.library = library
        self.clock = clock
        self.preview: Preview | None = None
        self._templates = jinja2.Environment(
            loader=jinja2.FileSystemLoader([root / "templates", _TEMPLATES]),
            autoescape=True,
            undefined=jinja2.StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self._templates.filters["day"] = self._day
        self._templates.filters["solid"] = _colour_solid
        self._templates.filters["state"] = self._state
        self._templates.filters["topic"] = _topic
        self._templates.globals["config"] = config
        self._templates.globals["draw_letters"] = letters.draw
        self._templates.globals["theme"] = themes.THEMES[config.theme]

    @property
    def problems(self) -> tuple[models.Problem, ...]:
        """All mistakes in the posts, and what visitors would notice."""
        warnings = {}
        if missing := letters.find_missing(self.config.art):
            warnings["art"] = header.explain_missing(missing)
        host = urllib.parse.urlsplit(self.config.url).hostname
        if host in _THIS_COMPUTER and not self.preview:
            warnings["url"] = (
                f"'url' is still {self.config.url}. The feed and shared "
                "links need the real address"
            )
        return (
            *(
                models.Problem(
                    settings.FILE_NAME,
                    settings.find_line(self.root, name),
                    "warning",
                    text,
                )
                for name, text in warnings.items()
            ),
            *self.library.problems,
        )

    @property
    def has_errors(self) -> bool:
        """Whether something has to be fixed before visitors come."""
        return any(problem.kind == "error" for problem in self.problems)

    def report(self) -> str:
        """Returns all mistakes and a line with numbers, as text."""
        live, drafts, scheduled = self.library.count(self.clock())
        kinds = [problem.kind for problem in self.problems]
        found = _count(kinds.count("error"), "error")
        if warnings := kinds.count("warning"):
            found += f", {_count(warnings, 'warning')}"
        return "\n".join(
            [
                *map(str, self.problems),
                (
                    f"{live} live, {_count(drafts, 'draft')}, "
                    f"{scheduled} scheduled. {found}."
                ),
            ]
        )

    def home(self, page: str) -> str | None:
        """Returns a page of the newest posts, or nothing.

        Args:
            page: The number of the page, as it was asked for.
        """
        found = self._list(self._visible(), page, "/")
        if found is None:
            return None
        return self._render("home.html", listing=found, topics=self._topics())

    def topic(self, tag: str, page: str) -> str | None:
        """Returns the posts about a topic, or nothing."""
        found = [post for post in self._visible() if tag in post.header.tags]
        listing = self._list(found, page, _topic(tag)) if found else None
        if listing is None:
            return None
        return self._render(
            "topic.html", tag=tag, listing=listing, topics=self._topics()
        )

    def post(self, slug: str) -> str | None:
        """Returns the page of a post, or nothing if there is none."""
        visible = self._visible()
        for index, post in enumerate(visible):
            if post.header.slug == slug:
                # After the oldest post comes the newest one again.
                following = visible[(index + 1) % len(visible)]
                return self._render(
                    "post.html",
                    post=post,
                    following=following if following != post else None,
                )
        return None

    def missing(self, path: str) -> str:
        """Returns the page for an address that leads nowhere."""
        addresses = {post.address: post for post in self._visible()}
        close = errors.closest(path, addresses)
        return self._render(
            "missing.html",
            path=path,
            close=addresses[close] if close else None,
        )

    def broken(self) -> str:
        """Returns the page for a mistake in mymi itself."""
        return self._render("broken.html")

    def _visible(self) -> tuple[models.Post, ...]:
        return self.library.visible(self.clock())

    def _topics(self) -> list[str]:
        """Returns all topics, the most used one first."""
        counts: dict[str, int] = {}
        for post in self._visible():
            for tag in post.header.tags:
                counts[tag] = counts.get(tag, 0) + 1
        return sorted(counts, key=lambda tag: (-counts[tag], tag))

    def _list(
        self, found: Sequence[models.Post], page: str, address: str
    ) -> Listing | None:
        """Cuts a list into pages. The first page can be empty."""
        size = self.config.posts_per_page
        number = int(page) if _NUMBER.fullmatch(page) else 0
        start = (number - 1) * size
        if number < 1 or (start >= len(found) and number > 1):
            return None
        newer = None
        if number > 1:
            newer = f"{address}?page={number - 1}" if number > 2 else address  # noqa: PLR2004 - the first page has no number.
        more = start + size < len(found)
        return Listing(
            posts=found[start : start + size],
            newer=newer,
            older=f"{address}?page={number + 1}" if more else None,
        )

    def _day(self, date: dt.datetime) -> str:
        """Writes a date like the pages do, in the time of the blog."""
        return f"{date.astimezone(self.config.timezone):%Y.%m.%d}"

    def _state(self, post: models.Post) -> str:
        """Says why visitors don't see a post yet, or nothing."""
        if post.header.draft:
            return "draft"
        return "scheduled" if post.header.date > self.clock() else ""

    def _render(self, name: str, **values: object) -> str:
        return self._templates.get_template(name).render(
            values, preview=self.preview
        )


def _colour_solid(solid: str) -> markupsafe.Markup:
    """Marks the places that get a soft colour, for the style file."""
    # There is nothing but spaces, `x` and line breaks in it.
    marked = re.sub("x+", lambda run: f"<i>{' ' * len(run[0])}</i>", solid)
    return markupsafe.Markup(marked)  # noqa: S704


def _count(number: int, name: str) -> str:
    return f"{number} {name}{'' if number == 1 else 's'}"


def _topic(tag: str) -> str:
    """Returns the address of a topic."""
    return f"/tags/{urllib.parse.quote(tag, safe='')}"


def read(
    root: pathlib.Path,
    environ: Mapping[str, str],
    *,
    everything: bool = False,
) -> Site:
    """Reads a blog.

    Mistakes in posts are in `library.problems` of the result.

    Args:
        root: The folder of the blog.
        environ: The environment variables. Some win over settings.
        everything: Shows drafts and scheduled posts too.

    Raises:
        errors.BlogError: There is a mistake in the settings.
    """
    config = settings.load(root, environ)
    with latex.Latex() as formulas:
        reader = markdown.Markdown(
            raw_html=config.raw_html,
            code=colours.draw,
            drawings=diagrams.KINDS,
            formula=formulas.draw,
        )
        library = posts.read(
            root,
            site=config.url,
            timezone=config.timezone,
            redirects=config.redirects,
            render=reader.read,
            now=dt.datetime.now(dt.UTC),
            everything=everything,
        )
    return Site(root, config, library)
