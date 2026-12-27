"""One running blog: what it knows, and how it fills in templates."""

from collections.abc import Callable, Iterator, Mapping, Sequence
import dataclasses
import datetime as dt
import hashlib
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
from mymi.blog import search
from mymi.blog import settings
from mymi.render import colours
from mymi.render import diagrams
from mymi.render import latex
from mymi.render import letters
from mymi.render import markdown
from mymi.render import scenes
from mymi.web import assets
from mymi.web import pictures
from mymi.web import themes

_FEED_LENGTH: Final = 20
_INDEX: Final = "index"
_NEVER: Final = dt.datetime.fromtimestamp(0, dt.UTC)
_NOT_XML: Final = re.compile(
    "[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]"
)
_NUMBER: Final = re.compile(r"[0-9]{1,6}")
_THIS_COMPUTER: Final = ("localhost", "127.0.0.1", "::1")
_TEMPLATES: Final = pathlib.Path(__file__).parent / "templates"
_OWN_TEMPLATES: Final = "templates"

type Visitor = Callable[[], int | None]
"""Returns the number of who looks at a page, if they have one."""


def _nobody() -> None:
    """Is the visitor of pages that show no number."""


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Listing[Item]:
    """A page of a longer list, and the way to the other pages."""

    items: Sequence[Item]
    before: Sequence[Item]
    """What is on the pages before this one."""
    count: int
    """How long the whole list is."""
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
        self._theme = themes.THEMES[config.theme]
        self._colours = themes.read_colours(config.theme)
        self._pictures: dict[str, bytes] = {}
        self._templates = jinja2.Environment(
            loader=jinja2.FileSystemLoader(
                [root / _OWN_TEMPLATES, _TEMPLATES]
            ),
            autoescape=True,
            undefined=jinja2.StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self._templates.filters["day"] = self._day
        self._templates.filters["found"] = _mark_found
        self._templates.filters["solid"] = _colour_solid
        self._templates.filters["state"] = self._state
        self._templates.filters["topic"] = _topic
        self._templates.globals["config"] = config
        self._templates.globals["assets"] = assets.find_root()
        self._templates.globals["count"] = _count
        self._templates.globals["draw_letters"] = letters.draw
        self._templates.globals["draw_night"] = scenes.draw_night
        self._templates.globals["draw_waves"] = scenes.draw_waves
        self._templates.globals["custom_css"] = self._find_custom_css()
        self._templates.globals["theme"] = self._theme

    def _find_custom_css(self) -> str:
        """Returns the address of the own styles, if there are any.

        It changes with the file, so nobody sees old styles.
        """
        if not self.config.custom_css:
            return ""
        path = self.root / settings.STATIC / self.config.custom_css
        version = hashlib.sha256(path.read_bytes()).hexdigest()[:10]
        name = urllib.parse.quote(self.config.custom_css)
        return f"/files/{name}?v={version}"

    @property
    def problems(self) -> tuple[models.Problem, ...]:
        """All mistakes in the posts, and what visitors would notice."""
        warnings = {}
        art, title = self.config.art, self.config.title
        if missing := letters.find_missing(art):
            warnings["art"] = header.explain_missing(missing)
        missing = letters.find_missing(title)
        if missing and self._theme.letters and not art:
            warnings["title"] = (
                f"there is no big letter for {' '.join(missing)}, so the "
                "title is normal text. Set an 'art' without it"
            )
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
            *self._check_templates(),
            *self.library.problems,
        )

    def _check_templates(self) -> Iterator[models.Problem]:
        """Finds templates of the blog that can't be read."""
        for path in sorted((self.root / _OWN_TEMPLATES).rglob("*.*")):
            name = path.relative_to(self.root / _OWN_TEMPLATES).as_posix()
            try:
                self._templates.get_template(name)
            except jinja2.TemplateSyntaxError as error:
                yield models.Problem(
                    f"{_OWN_TEMPLATES}/{error.name}",
                    error.lineno,
                    "error",
                    f"this template can't be read: {error.message}",
                )
            except (OSError, UnicodeDecodeError, jinja2.TemplateNotFound):
                # Something else, such as a file of an editor.
                continue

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

    def home(
        self, page: str, *, part: bool = False, visitor: Visitor = _nobody
    ) -> str | None:
        """Returns a page of the newest posts, or nothing.

        Args:
            page: The number of the page, as it was asked for.
            part: Leaves out everything around the posts.
            visitor: Returns the number to show at the bottom. It is
                only called if the page has a place for it.
        """
        found = self._list(self._visible(), page, "/")
        return self._list_page("home.html", found, part=part, visitor=visitor)

    def topic(
        self,
        tag: str,
        page: str,
        *,
        part: bool = False,
        visitor: Visitor = _nobody,
    ) -> str | None:
        """Returns the posts about a topic, or nothing."""
        found = [post for post in self._visible() if tag in post.header.tags]
        listing = self._list(found, page, _topic(tag)) if found else None
        return self._list_page(
            "topic.html", listing, tag=tag, part=part, visitor=visitor
        )

    def find(
        self,
        query: str,
        page: str,
        *,
        part: bool = False,
        visitor: Visitor = _nobody,
    ) -> str | None:
        """Returns the posts with some words, or all without any."""
        query = _shorten(query)
        if not query:
            listing = self._list(self._visible(), page, "/search")
            return self._list_page(
                "search.html", listing, part=part, visitor=visitor
            )
        found = self.library.find(query, self.clock())
        listing = self._list(found, page, "/search", q=query)
        matches = self.library.mark(query, listing.items) if listing else []
        return self._list_page(
            "search.html",
            listing,
            matches=matches,
            query=query,
            part=part,
            visitor=visitor,
        )

    def post(self, slug: str, *, visitor: Visitor = _nobody) -> str | None:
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
                    visitor=visitor,
                )
        return None

    def source(self, slug: str) -> str | None:
        """Returns a post as Markdown, or nothing if there is none."""
        post = self._find(slug)
        if post is None:
            return None
        return f"# {post.header.title}\n\n{post.source.strip()}\n"

    def picture(self, name: str) -> bytes | None:
        """Returns the picture for a shared link as PNG, or nothing.

        Args:
            name: The address of a post without the slash, or `index`
                for the home page.
        """
        if name == _INDEX:
            title, art = self.config.title, self.config.art
            words = pictures.Words(
                title=self.config.description or title,
                blog=title,
                art=self._draw_art(art or title, title),
            )
        elif post := self._find(name):
            words = pictures.Words(
                title=post.header.title,
                date=self._day(post.header.date),
                topic=post.header.tags[0] if post.header.tags else "",
                blog=self.config.title,
                art=self._draw_art(post.header.art, post.document.text),
            )
        else:
            return None
        if name not in self._pictures:
            self._pictures[name] = pictures.draw(
                words, self._colours, self._theme.fonts
            )
        return self._pictures[name]

    def feed(self) -> str:
        """Returns the newest posts with their whole text, as Atom."""
        newest = self._visible()[:_FEED_LENGTH]
        dates = [post.header.updated or post.header.date for post in newest]
        return self._render_xml(
            "feed.xml", posts=newest, updated=max(dates, default=_NEVER)
        )

    def sitemap(self) -> str:
        """Returns the addresses of all pages, for search engines."""
        return self._render_xml(
            "sitemap.xml", posts=self._visible(), topics=self._topics()
        )

    def robots(self) -> str:
        """Returns what search engines may read."""
        return self._render("robots.txt")

    def redirect(self, path: str) -> str | None:
        """Returns where an old address leads now, or nothing."""
        for old, new in self.config.redirects.items():
            if urllib.parse.unquote(old).rstrip("/") == path.rstrip("/"):
                return new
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
        try:
            return self._render("broken.html")
        except Exception:  # noqa: BLE001 - this page must always work.
            # A template of the blog can be what is broken.
            own = self._templates.overlay(
                loader=jinja2.FileSystemLoader(_TEMPLATES)
            )
            return own.get_template("broken.html").render(preview=None)

    def describe_size(self) -> str:
        """Returns the number of visible posts, such as `5 posts`."""
        return _count(len(self._visible()), "post")

    def _visible(self) -> tuple[models.Post, ...]:
        return self.library.visible(self.clock())

    def _find(self, slug: str) -> models.Post | None:
        return next(
            (post for post in self._visible() if post.header.slug == slug),
            None,
        )

    def _draw_art(self, art: str, text: str) -> letters.Art | None:
        return letters.draw(art, text) if self._theme.letters else None

    def _topics(self) -> list[str]:
        """Returns all topics, the most used one first."""
        counts: dict[str, int] = {}
        for post in self._visible():
            for tag in post.header.tags:
                counts[tag] = counts.get(tag, 0) + 1
        return sorted(counts, key=lambda tag: (-counts[tag], tag))

    def _list[Item](
        self, found: Sequence[Item], page: str, path: str, **query: str
    ) -> Listing[Item] | None:
        """Cuts a list into pages. The first page can be empty."""

        def address(number: int) -> str:
            values = query | ({"page": str(number)} if number > 1 else {})
            return f"{path}?{urllib.parse.urlencode(values)}".rstrip("?")

        size = self.config.posts_per_page
        number = int(page) if _NUMBER.fullmatch(page) else 0
        start = (number - 1) * size
        if number < 1 or (start >= len(found) and number > 1):
            return None
        more = start + size < len(found)
        return Listing(
            items=found[start : start + size],
            before=found[:start],
            count=len(found),
            newer=address(number - 1) if number > 1 else None,
            older=address(number + 1) if more else None,
        )

    def _list_page(
        self,
        name: str,
        listing: Listing[models.Post] | None,
        *,
        part: bool,
        visitor: Visitor,
        **values: object,
    ) -> str | None:
        """Fills in one of the pages with posts, if there is one."""
        if listing is None:
            return None
        nothing = {"matches": (), "query": "", "tag": ""}
        return self._render(
            name,
            **{**nothing, **values},
            listing=listing,
            topics=self._topics(),
            part=part,
            visitor=visitor,
        )

    def _day(self, date: dt.datetime) -> str:
        """Writes a date like the pages do, in the time of the blog."""
        return f"{date.astimezone(self.config.timezone):%Y.%m.%d}"

    def _state(self, post: models.Post) -> str:
        """Says why visitors don't see a post yet, or nothing."""
        if post.header.draft:
            return "draft"
        return "scheduled" if post.header.date > self.clock() else ""

    def _render_xml(self, name: str, **values: object) -> str:
        """Fills in a template, without the signs that break XML."""
        return _NOT_XML.sub("", self._render(name, **values))

    def _render(self, name: str, **values: object) -> str:
        return self._templates.get_template(name).render(
            values, preview=self.preview
        )


def find_address(query: str) -> str:
    """Returns the address of a search, or of all posts without one."""
    query = _shorten(query)
    return f"/search?{urllib.parse.urlencode({'q': query})}" if query else "/"


def _shorten(query: str) -> str:
    return query.strip()[: search.LONGEST].strip()


def _mark_found(text: str) -> markupsafe.Markup:
    """Marks the words that a search has found."""
    marked = re.sub(
        f"{search.START}([^{search.START}{search.END}]*){search.END}",
        r"<mark>\1</mark>",
        str(markupsafe.escape(text)),
    )
    return markupsafe.Markup(marked)  # noqa: S704 - it is escaped before.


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
            config,
            render=reader.read,
            now=dt.datetime.now(dt.UTC),
            everything=everything,
        )
    return Site(root, config, library)
