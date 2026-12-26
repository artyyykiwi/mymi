"""Finds the posts of a blog, and decides which ones are visible."""

from collections.abc import Callable, Iterable, Mapping
import datetime as dt
import pathlib

from mymi import errors
from mymi import models
from mymi.blog import header
from mymi.blog import links
from mymi.blog import search
from mymi.blog import settings
from mymi.render import markdown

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

        This and `find` are the only ways to get posts. So no page can
        show a draft by accident.
        """
        return tuple(post for post in self._posts if self._shows(post, now))

    def find(self, query: str, now: dt.datetime) -> list[models.Post]:
        """Finds words in the posts that may be seen now, best first."""
        return [
            post for post in self._index.find(query) if self._shows(post, now)
        ]

    def mark(
        self, query: str, posts: Iterable[models.Post]
    ) -> list[search.Match]:
        """Marks the words of a search in some of the posts it found."""
        return self._index.mark(query, posts)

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


def read(
    root: pathlib.Path,
    config: settings.Settings,
    *,
    render: Read,
    now: dt.datetime,
    everything: bool = False,
) -> Library:
    """Reads all posts of a blog.

    Args:
        root: The folder of the blog.
        config: The settings of the blog. Their links are checked too.
        render: Turns Markdown into HTML.
        now: Links to posts that appear later are warnings.
        everything: Shows drafts and scheduled posts too.

    Raises:
        errors.BlogError: The folder with the posts can't be read.
    """
    folder = root / "posts"
    try:
        # `rglob` would say nothing, and the blog would be empty.
        next(folder.iterdir(), None)
    except FileNotFoundError:
        pass
    except OSError as error:
        raise errors.BlogError(
            f"{folder} can't be read: {error.strerror}"
        ) from error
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
        parts[name] = header.split(text, file, path.stem, config.timezone)
        problems.extend(parts[name].problems)
    addresses = _collect_addresses(parts, problems)
    known = links.Known(root, parts, addresses, config.redirects)
    found = []
    for name, part in parts.items():
        slug = part.header.slug if part.header else pathlib.Path(name).stem
        document = render(
            part.body,
            part.first_line,
            f"{config.url}/{slug}",
            links.Places(known, name),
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
    problems.extend(links.check(found, now))
    problems.extend(links.check_settings(root, config, known, found, now))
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
