"""What the parts of mymi hand to each other."""

import dataclasses
import datetime as dt
from typing import Final, Literal

CARDS: Final = ("mustard", "sage", "rose", "lavender", "clay", "bone")


@dataclasses.dataclass(frozen=True, slots=True, order=True)
class Problem:
    """A mistake in a file of the blog."""

    file: str
    """Relative to the folder of the blog, such as `posts/ping.md`."""
    line: int
    kind: Literal["error", "warning"]
    text: str

    def __str__(self) -> str:
        """Returns the line that `mymi check` prints."""
        return f"{self.file}:{self.line}: {self.kind}: {self.text}"


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Drawing:
    """A code block, a diagram or an animation as HTML."""

    html: str
    feed: str
    """For feed readers, which have neither our styles nor scripts."""
    warnings: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Heading:
    """A heading that has its own address."""

    level: int
    id: str
    text: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Link:
    """A link in a post, with its final address."""

    line: int
    href: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Document:
    """The text of a post as HTML, and what was found in it."""

    before: str
    """Everything before the first drawing, or the whole text."""
    drawing: str
    """The first drawing, or nothing."""
    after: str
    feed: str
    """The HTML for feed readers, with full addresses."""
    text: str
    """All words without markup, code included, for the search."""
    summary: str
    """The beginning of the text, for posts without a summary."""
    minutes: int
    """How long it takes to read."""
    headings: tuple[Heading, ...]
    anchors: tuple[str, ...]
    """More parts that links can lead to, from HTML in the post."""
    links: tuple[Link, ...]
    formulas: bool
    """Whether there is a formula, which needs the styles of KaTeX."""
    problems: tuple[tuple[int, Literal["error", "warning"], str], ...]
    """The line, the kind and the text of every mistake."""

    @property
    def html(self) -> str:
        """The whole text."""
        return self.before + self.drawing + self.after


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Header:
    """The settings at the top of a post, checked."""

    title: str
    date: dt.datetime
    slug: str
    updated: dt.datetime | None = None
    summary: str = ""
    tags: tuple[str, ...] = ()
    draft: bool = False
    author: str = ""
    art: str = ""
    card: str = ""
    toc: bool = True


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Post:
    """A post without mistakes in its header."""

    file: str
    header: Header
    source: str
    """The Markdown below the header."""
    document: Document

    @property
    def address(self) -> str:
        """The address on the blog, such as `/ping`."""
        return f"/{self.header.slug}"

    @property
    def summary(self) -> str:
        """One line about the post."""
        return self.header.summary or self.document.summary
