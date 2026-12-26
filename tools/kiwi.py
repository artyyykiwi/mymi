"""Draws the night scene of the theme `kiwi`.

    uv run tools/kiwi.py fira-code.woff2

The file is a variable font, from https://fontsource.org. The scene is
saved in the package as text, so the blog doesn't have to draw it.
"""

from collections.abc import Sequence
import json
import pathlib
import random
import sys
from typing import Final

from PIL import Image
from PIL import ImageDraw
from PIL import ImageOps

import shapes

_GOAL: Final = pathlib.Path(__file__).parents[1] / "src/mymi/render/kiwi.json"
_COLUMNS: Final = 135
_SKY: Final = 11
"""Lines with stars. The grass is below them."""

_BIRD: Final = (36, 13)
_MOON: Final = (11, 7)
_SCALE: Final = 8
"""How much larger shapes are drawn, for smooth edges."""
# The lines lean to the left. For a bird that walks to the right, they
# are turned around.
_FEATHERS: Final = "/,;/';,/:',/;"

type _Point = tuple[float, float]


class _Sheet:
    """A picture in shades of grey. Points are in its small size."""

    def __init__(self, cells: tuple[int, int]) -> None:
        width, height = shapes.CELL
        self._size = (cells[0] * width, cells[1] * height)
        large = (self._size[0] * _SCALE, self._size[1] * _SCALE)
        self._image = Image.new("L", large)
        self._canvas = ImageDraw.Draw(self._image)

    def oval(
        self, center: _Point, size: _Point, *, turn: float = 0, ink: int = 255
    ) -> None:
        """Draws an oval that is turned to the left by some degrees."""
        shape = Image.new("L", self._image.size)
        (x, y), (width, height) = center, size
        box = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
        ImageDraw.Draw(shape).ellipse([side * _SCALE for side in box], 255)
        middle = (x * _SCALE, y * _SCALE)
        shape = shape.rotate(turn, center=middle)
        self._image.paste(ink, mask=shape)

    def shape(self, *points: _Point) -> None:
        self._canvas.polygon(
            [(x * _SCALE, y * _SCALE) for x, y in points], 255
        )

    def line(self, width: float, *points: _Point) -> None:
        self._canvas.line(
            [(x * _SCALE, y * _SCALE) for x, y in points],
            255,
            round(width * _SCALE),
            joint="curve",
        )

    def finish(self) -> Image.Image:
        return self._image.resize(self._size, Image.Resampling.BOX)


def _draw_pose(
    head: _Point, tip: _Point, feet: Sequence[tuple[float, float]]
) -> tuple[Image.Image, Image.Image, _Point]:
    """Draws a bird that looks to the right.

    Args:
        head: The middle of the head.
        tip: The end of the beak.
        feet: Where each foot is, and how high above the ground.

    Returns:
        The feathers, then beak and legs, and the place of the eye.
    """
    feathers, bones = _Sheet(_BIRD), _Sheet(_BIRD)
    feathers.oval((60, 60), (118, 88), turn=16)
    x, y = head
    feathers.oval(head, (42, 40))
    # The neck: from the shoulders to the back of the head.
    feathers.shape((70, 20), (x - 8, y - 18), (x + 8, y + 18), (106, 78))
    dx, dy = tip[0] - x, tip[1] - y
    length = (dx**2 + dy**2) ** 0.5
    dx, dy = dx / length, dy / length
    start = (x + 17 * dx, y + 17 * dy)
    middle = (x + length * 0.62 * dx - 3 * dy, y + length * 0.62 * dy + 3 * dx)
    bones.line(9, start, (start[0] + 8 * dx, start[1] + 8 * dy))
    bones.line(6, start, middle)
    bones.line(4, middle, tip)
    for hip, (foot, lift) in zip(((62, 98), (88, 96)), feet, strict=True):
        ground = 151 - lift
        knee = ((hip[0] + foot) / 2 + 5, 122 - lift / 2)
        bones.line(8, hip, knee, (foot, ground - 4))
        bones.shape(
            (foot - 8, ground + 5),
            (foot - 4, ground - 7),
            (foot + 6, ground - 7),
            (foot + 21, ground + 5),
        )
    eye = (x + 9 * dx + 5 * dy, y + 9 * dy - 5 * dx)
    return feathers.finish(), bones.finish(), eye


_UP: Final = ((138, 25), (207, 50))
_POSES: Final = (
    # Walking: one foot in front, one passes, and the other way round.
    (*_UP, ((40, 0), (104, 0))),
    (*_UP, ((58, 10), (90, 0))),
    (*_UP, ((74, 0), (74, 0))),
    (*_UP, ((62, 0), (94, 10))),
    # Pecking: on the way down, and with the beak on the ground.
    ((142, 62), (186, 118), ((54, 0), (90, 0))),
    ((136, 92), (166, 152), ((54, 0), (90, 0))),
)


def _write_bird(
    known: shapes.Shapes,
    feathers: Image.Image,
    bones: Image.Image,
    eye: _Point,
    *,
    left: bool,
) -> dict[str, list[str]]:
    """Turns a pose into characters, and says which are bones."""
    width, height = shapes.CELL
    pattern = _FEATHERS if left else _FEATHERS.replace("/", "\\")
    if left:
        feathers, bones = ImageOps.mirror(feathers), ImageOps.mirror(bones)
        eye = (feathers.width - eye[0], eye[1])
    whole = Image.composite(bones, feathers, bones)
    lines, colours = [], []
    for row, line in enumerate(known.draw(whole).lines):
        text, colour = "", ""
        for column, sign in enumerate(line):
            cell = (
                column * width,
                row * height,
                (column + 1) * width,
                (row + 1) * height,
            )
            ink = [
                sum(image.crop(cell).tobytes()) for image in (feathers, bones)
            ]
            bone = ink[1] >= ink[0]
            if (column, row) == (eye[0] // width, eye[1] // height):
                text += "o"
                bone = True
            elif sign == shapes.INSIDE and bone:
                text += "@"
            elif sign == shapes.INSIDE:
                text += pattern[(column + row * 5) % len(pattern)]
            else:
                text += sign
            colour += " " if sign == " " else "b" if bone else "f"
        lines.append(text)
        colours.append(colour)
    return {"lines": lines, "colours": colours}


def _draw_moon(known: shapes.Shapes) -> list[str]:
    sheet = _Sheet(_MOON)
    sheet.oval((23, 42), (84, 80))
    sheet.oval((8, 34), (72, 72), ink=0)
    return [
        line.replace(shapes.INSIDE, "@")
        for line in known.draw(sheet.finish()).lines
    ]


def _place_stars(chance: random.Random) -> list[str]:
    sky = [[" "] * _COLUMNS for _ in range(_SKY)]
    for column in range(1, _COLUMNS, 5):
        # The moon is in the way, on wide and on narrow screens.
        if any(edge - 24 < column < edge - 6 for edge in (60, _COLUMNS)):
            continue
        row = chance.randrange(_SKY)
        sky[row][column + chance.randrange(4)] = chance.choice("..++*")
    return ["".join(row).rstrip() for row in sky]


def _grow_grass(chance: random.Random) -> list[str]:
    """Returns three lines. The lowest one is the thickest."""
    lines = []
    for gaps, ends in ((0.86, [" "]), (0.35, ["", "", ","]), (0, ["", ","])):
        line = ""
        while len(line) < _COLUMNS:
            if chance.random() < gaps:
                line += " " * chance.randint(1, 3)
            else:
                line += chance.choice("\\|/") * chance.randint(1, 3)
                line += chance.choice(ends)
        lines.append(line[:_COLUMNS])
    return lines


def main(fira_code: str) -> None:
    """Draws the scene and saves it."""
    known = shapes.Shapes(pathlib.Path(fira_code))
    chance = random.Random(12)  # noqa: S311 - always the same meadow.
    poses = [_draw_pose(*pose) for pose in _POSES]
    scene = {
        "right": [_write_bird(known, *pose, left=False) for pose in poses],
        "left": [_write_bird(known, *pose, left=True) for pose in poses],
        "moon": _draw_moon(known),
        "stars": [_place_stars(chance) for _ in range(2)],
        "grass": _grow_grass(chance),
    }
    text = json.dumps(scene, ensure_ascii=False, indent=1)
    _GOAL.write_text(text + "\n", "utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
