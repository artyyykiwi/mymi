"""Turns pictures into characters by comparing shapes.

A picture is cut into cells. Every cell becomes the character that is
filled in the same places, not only equally dark. That keeps the edges
of a drawing clean.
"""

import dataclasses
import pathlib
from typing import Final

from PIL import Image
from PIL import ImageDraw
from PIL import ImageFont

CELL: Final = (6, 12)
"""The size of a cell. A character of Fira Code has the same shape."""
INSIDE: Final = "\N{MIDDLE DOT}"
"""Stands for a cell that is full. Words go there later."""

_FIELDS: Final = (3, 6)
_EMPTY: Final = 0.02
_FULL: Final = 0.97
_SCALE: Final = 10
"""How much larger characters are drawn to measure them."""
_WEIGHT: Final = 600


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Drawing:
    """A picture made of characters."""

    lines: list[str]
    solid: list[str]
    """An `x` for every cell that is more than half full."""


class Shapes:
    """Knows the shape of every character of a font."""

    def __init__(self, font: pathlib.Path) -> None:
        """Measures all characters that a keyboard has."""
        width, height = (side * _SCALE for side in CELL)
        # Fira Code is 0.6 em wide, and 1.2 em from the top of its box
        # to the bottom, so a cell holds exactly one character.
        face = ImageFont.truetype(font, height / 1.2)
        face.set_variation_by_axes([_WEIGHT])
        self._shapes = {}
        for character in map(chr, range(ord("!"), ord("~") + 1)):
            image = Image.new("L", (width, height))
            ImageDraw.Draw(image).text((0, 0), character, 255, face)
            self._shapes[character] = _measure(image)

    def draw(self, image: Image.Image) -> Drawing:
        """Turns a picture in shades of grey into characters.

        White is ink. The size has to be a multiple of `CELL`.
        """
        width, height = CELL
        lines, solid = [], []
        for top in range(0, image.height, height):
            line, behind = "", ""
            for left in range(0, image.width, width):
                cell = image.crop((left, top, left + width, top + height))
                fields = _measure(cell)
                filled = sum(fields) / len(fields)
                line += self._pick(fields, filled)
                behind += "x" if filled > 1 / 2 else " "
            lines.append(line.rstrip())
            solid.append(behind.rstrip())
        return Drawing(lines=lines, solid=solid)

    def _pick(self, fields: list[float], filled: float) -> str:
        if filled < _EMPTY:
            return " "
        if filled > _FULL:
            return INSIDE

        def differ(character: str) -> float:
            shape = self._shapes[character]
            return sum(
                (one - other) ** 2
                for one, other in zip(fields, shape, strict=True)
            )

        return min(self._shapes, key=differ)


def _measure(image: Image.Image) -> list[float]:
    """Returns how full every field of a cell is, from 0 to 1."""
    small = image.resize(_FIELDS, Image.Resampling.BOX)
    return [value / 255 for value in small.tobytes()]
