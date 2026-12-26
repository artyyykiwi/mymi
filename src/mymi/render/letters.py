"""Puts the big letters together, which are drawings made of characters.

`tools/letters.py` made the letters once. Here they are only put side by
side, so nobody needs the font.
"""

import dataclasses
import functools
import json
import pathlib
import re
from typing import Final, Literal, TypedDict

WIDE: Final = 170
"""The longest line of the version for wide screens, in characters."""
NARROW: Final = 80
INSIDE: Final = "\N{MIDDLE DOT}"
"""Stands for a place inside of a letter, where the words go."""

_ROW_STEP: Final = 5
"""How much later every row starts in the words."""
_SPACE: Final = 7
_LONGEST_WORDS: Final = 400


class _Letter(TypedDict):
    lines: list[str]
    solid: list[str]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Drawing:
    """Big letters, for one width of the screen."""

    shape: str
    """The letters, with `INSIDE` where the words go."""
    text: str
    """The letters, filled with words."""
    solid: str
    """An `x` for every place that gets a soft colour behind it."""
    columns: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Art:
    """Big letters, with everything that a page needs to show them."""

    words: str
    """What flows through the letters."""
    wide: Drawing
    narrow: Drawing


def find_missing(art: str) -> str:
    """Returns the characters that no big letter exists for."""
    known = _load().keys() | {" ", "|"}
    return "".join(
        dict.fromkeys(sign for sign in art if sign.lower() not in known)
    )


@functools.lru_cache(maxsize=1024)
def draw(art: str, words: str) -> Art | None:
    """Draws big letters, or nothing if one of them doesn't exist.

    Args:
        art: What to write. A `|` breaks the line in the narrow version.
        words: What to fill the letters with.
    """
    if not art.strip(" |") or find_missing(art):
        return None
    # Only signs that are exactly one character wide keep the shape.
    plain = re.sub(r"[^!-~]+", "_", words[:_LONGEST_WORDS]).strip("_")
    plain = (plain or re.sub(r"[ |]+", "_", art)) + "_"
    lines = [line for line in art.lower().split("|") if line.strip()]
    return Art(
        words=plain,
        wide=_draw([art.lower().replace("|", "")], plain, WIDE),
        narrow=_draw(lines, plain, NARROW),
    )


def fill(shape: str, words: str) -> str:
    """Writes words into letters. `mymi.js` does it the same way."""
    return "\n".join(
        "".join(
            words[(column + row * _ROW_STEP) % len(words)]
            if sign == INSIDE
            else sign
            for column, sign in enumerate(line)
        )
        for row, line in enumerate(shape.split("\n"))
    )


def _draw(lines: list[str], words: str, limit: int) -> Drawing:
    shape: list[str] = []
    solid: list[str] = []
    for line in lines:
        for part in _wrap(line, limit):
            rows = [_join(part, "lines"), _join(part, "solid")]
            # Most words have nothing above or below them.
            used = [bool(row.strip()) for row in rows[0]]
            first, last = used.index(True), len(used) - used[::-1].index(True)
            gap = [""] if shape else []
            shape += gap + rows[0][first:last]
            solid += gap + rows[1][first:last]
    left = min(len(row) - len(row.lstrip()) for row in shape if row)
    text = "\n".join(row[left:] for row in shape)
    return Drawing(
        shape=text,
        text=fill(text, words),
        solid="\n".join(row[left:] for row in solid),
        columns=max(map(len, text.split("\n"))),
    )


def _wrap(line: str, limit: int) -> list[str]:
    """Breaks a line between words, so that no part is too long."""
    parts: list[str] = []
    for word in line.split():
        longer = f"{parts[-1]} {word}" if parts else word
        if parts and _measure(longer) <= limit:
            parts[-1] = longer
        else:
            parts.append(word)
    return parts


def _measure(text: str) -> int:
    return sum(_width(sign) for sign in text)


def _width(sign: str) -> int:
    if sign == " ":
        return _SPACE
    return max(map(len, _load()[sign]["lines"]))


def _join(text: str, kind: Literal["lines", "solid"]) -> list[str]:
    """Puts letters side by side, and returns the rows."""
    letters = [
        (
            [""] * _count_rows() if sign == " " else _load()[sign][kind],
            _width(sign),
        )
        for sign in text
    ]
    return [
        "".join(rows[row].ljust(width) for rows, width in letters).rstrip()
        for row in range(_count_rows())
    ]


def _count_rows() -> int:
    return len(_load()["a"]["lines"])


@functools.cache
def _load() -> dict[str, _Letter]:
    path = pathlib.Path(__file__).parent / "letters.json"
    letters: dict[str, _Letter] = json.loads(path.read_text("utf-8"))
    return letters
