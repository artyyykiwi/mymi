"""Reads the settings at the top of a post, and explains mistakes."""

from collections.abc import Callable, Mapping, Sequence
import dataclasses
import datetime as dt
import io
import re
from typing import Any, Final
import unicodedata

import yaml

from mymi import errors
from mymi import models
from mymi.render import letters

TAKEN: Final = (
    "feed",
    "files",
    "health",
    "index",
    "og",
    "robots",
    "search",
    "sitemap",
    "static",
    "tags",
)
"""Addresses that the blog needs for itself."""

_SLUG: Final = re.compile(r"[\w~-]+")
_NO_SPACE: Final = re.compile(r"(\w+):(?=[^\s:/])")
"""A setting such as `title:ping`, which is only a text to YAML."""

_OLD_NAMES: Final = {
    "publish_date": "date",
    "snippet": "summary",
    "description": "summary",
    "pathname": "slug",
}
"""What deno_blog calls the settings."""


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Parts:
    """A file, split into its settings and its text."""

    header: models.Header | None
    """Nothing, if there is an error in it."""
    body: str
    first_line: int
    """Where the body starts in the file, counted from 1."""
    problems: tuple[models.Problem, ...]


def split(text: str, file: str, name: str, timezone: dt.tzinfo) -> Parts:
    """Reads the settings of a post.

    Args:
        text: The whole file.
        file: What the file is called in messages.
        name: The address of the post, unless it sets another one.
        timezone: The time zone of dates that don't have one.
    """
    # Not `splitlines`: it also breaks at signs that are part of a line.
    lines = io.StringIO(text).readlines()
    end = next(
        (
            number
            for number, line in enumerate(lines[1:], start=1)
            if line.rstrip() == "---"
        ),
        None,
    )
    if not lines or lines[0].rstrip() != "---" or end is None:
        problem = models.Problem(
            file,
            1,
            "error",
            "the file has to start with its settings, between two lines "
            "that say ---",
        )
        return Parts(header=None, body=text, first_line=1, problems=(problem,))
    reader = _Reader(file, timezone)
    header = reader.read("".join(lines[1:end]), name)
    return Parts(
        header=header,
        body="".join(lines[end + 1 :]),
        first_line=end + 2,
        problems=tuple(reader.problems),
    )


def explain_missing(signs: str) -> str:
    """Says that there are no big letters for some characters."""
    return (
        f"there is no big letter for {' '.join(signs)}, so 'art' is not shown"
    )


class _Reader:
    """Reads one header, and collects what is wrong."""

    def __init__(self, file: str, timezone: dt.tzinfo) -> None:
        self.problems: list[models.Problem] = []
        self._file = file
        self._timezone = timezone

    def read(self, text: str, name: str) -> models.Header | None:
        values: dict[str, Any] = {}
        lines: dict[str, int] = {}
        pairs = self._parse(text)
        if self.problems:
            return None
        for key, node in pairs:
            # The first line of the file is the one with ---.
            line = key.start_mark.line + 2
            field = _OLD_NAMES.get(str(key.value), str(key.value))
            if field in values:
                self._add(line, f"'{field}' is there twice. Remove one")
                continue
            try:
                values[field] = self._check(field, node)
                lines[field] = line
            except errors.MistakeError as error:
                values.setdefault(field, None)
                self._add(line, str(error))
        for field, example in (("title", "ping"), ("date", "2026-12-26")):
            if field not in values:
                self._add(
                    1,
                    f"'{field}' is missing. Add a line such as "
                    f"{field}: {example}",
                )
        values.setdefault("slug", name)
        self._check_address(values["slug"], lines.get("slug"))
        if self.problems:
            return None
        if missing := letters.find_missing(values.get("art", "")):
            text = explain_missing(missing)
            self.problems.append(
                models.Problem(self._file, lines["art"], "warning", text)
            )
        return models.Header(**values)

    def _add(self, line: int, text: str) -> None:
        self.problems.append(models.Problem(self._file, line, "error", text))

    def _parse(self, text: str) -> list[tuple[yaml.Node, yaml.Node]]:
        """Reads the YAML, but doesn't turn it into Python values.

        YAML makes a number of `2026` and a date of `2026-12-26`, but a
        text of `2026-12-26 21:00`. The words as they were written are
        easier to check. This also keeps the line numbers.
        """
        try:
            node = yaml.compose(text, Loader=yaml.SafeLoader)
        except yaml.MarkedYAMLError as error:
            self._add(*_explain(error, text.split("\n")))
            return []
        except yaml.YAMLError as error:
            self._add(1, f"this can't be read: {str(error).splitlines()[0]}")
            return []
        if node is None:
            return []
        if not isinstance(node, yaml.MappingNode):
            self._add(2, "settings look like this: title: my first post")
            return []
        pairs: list[tuple[yaml.Node, yaml.Node]] = node.value
        return pairs

    def _check(self, name: str, node: yaml.Node) -> object:
        if name not in _CHECKS:
            everything = f"The settings are: {', '.join(_CHECKS)}"
            raise errors.MistakeError(
                errors.unknown("setting", name, _CHECKS, everything)
            )
        value = _CHECKS[name](name, node)
        if isinstance(value, dt.datetime) and value.tzinfo is None:
            return value.replace(tzinfo=self._timezone)
        return value

    def _check_address(self, slug: str | None, line: int | None) -> None:
        """Checks the address, which often comes from the file name."""
        if slug is None:
            return
        hint = "Choose another 'slug'" if line else "Set a 'slug'"
        if slug in TAKEN:
            self._add(
                line or 1, f"the blog needs the address /{slug} itself. {hint}"
            )
        elif not _SLUG.fullmatch(_drop_marks(slug)):
            self._add(
                line or 1,
                f"{slug!r} can't be an address. {hint} with only letters, "
                "digits, - and _",
            )


def _explain(
    error: yaml.MarkedYAMLError, lines: Sequence[str]
) -> tuple[int, str]:
    """Returns the line of the file with the mistake, and what it is.

    YAML names the line where it gave up. The mistake is often above it.
    """
    last = error.problem_mark.line if error.problem_mark else 0
    first = error.context_mark.line if error.context_mark else last
    for number, line in enumerate(lines[: last + 1]):
        match = _NO_SPACE.match(line)
        if match and _OLD_NAMES.get(match[1], match[1]) in _CHECKS:
            return number + 2, f"there is no space after '{match[1]}:'"
    context, reason = str(error.context), str(error.problem)
    if "quoted scalar" in context:
        return first + 2, "this quote is never closed"
    if "flow sequence" in context or "flow mapping" in context:
        return first + 2, "this bracket is never closed, or a comma is missing"
    if "simple key" in context:
        return first + 2, "settings look like this: title: my first post"
    if "mapping values are not allowed" in reason:
        reason = 'text with a colon in it needs "quotes"'
    return last + 2, f"this can't be read: {reason}"


def _drop_marks(text: str) -> str:
    """Leaves out accents and vowel signs, which are no letters."""
    return "".join(
        sign for sign in text if not unicodedata.category(sign).startswith("M")
    )


def _text(name: str, node: yaml.Node) -> str:
    if not isinstance(node, yaml.ScalarNode):
        raise errors.MistakeError(f"'{name}' has to be one line of text")
    if node.tag.endswith(":null"):
        return ""
    return " ".join(str(node.value).split())


def _title(name: str, node: yaml.Node) -> str:
    text = _text(name, node)
    if not text:
        raise errors.MistakeError(f"'{name}' is empty")
    return text


def _date(name: str, node: yaml.Node) -> dt.datetime:
    text = _text(name, node)
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        raise errors.MistakeError(
            f"'{name}' has to look like 2026-12-26 or 2026-12-26 16:00, "
            f"not {text!r}"
        ) from None


def _switch(name: str, node: yaml.Node) -> bool:
    text = _text(name, node).lower()
    if text not in {"true", "false"}:
        raise errors.MistakeError(f"'{name}' has to be true or false")
    return text == "true"


def _tags(name: str, node: yaml.Node) -> tuple[str, ...]:
    if isinstance(node, yaml.SequenceNode):
        tags = [_text(name, entry) for entry in node.value]
    else:
        tags = [tag.strip() for tag in _text(name, node).split(",")]
    for tag in tags:
        if "/" in tag:
            raise errors.MistakeError(f"a topic can't have a '/': {tag}")
    # A dictionary keeps the order and drops what is there twice.
    return tuple(dict.fromkeys(tag for tag in tags if tag))


def _slug(name: str, node: yaml.Node) -> str:
    return _title(name, node).removeprefix("/")


def _card(name: str, node: yaml.Node) -> str:
    text = _text(name, node)
    if text and text not in models.CARDS:
        everything = f"The cards are: {', '.join(models.CARDS)}"
        raise errors.MistakeError(
            errors.unknown("card", text, models.CARDS, everything)
        )
    return text


_CHECKS: Final[Mapping[str, Callable[[str, yaml.Node], object]]] = {
    "title": _title,
    "date": _date,
    "updated": _date,
    "summary": _text,
    "tags": _tags,
    "draft": _switch,
    "slug": _slug,
    "author": _text,
    "art": _text,
    "card": _card,
    "toc": _switch,
}
"""Every setting of a post, and the function that checks it."""
