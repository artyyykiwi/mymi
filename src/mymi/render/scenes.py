"""The drawings that move on the home page of `kiwi` and `bitmap`.

The browser only shows, hides and shifts what is drawn here. So there
is something to see without JavaScript too.
"""

from collections.abc import Mapping
import dataclasses
import functools
import html
import itertools
import json
import math
import pathlib
from typing import Final

_KIWI: Final = pathlib.Path(__file__).with_name("kiwi.json")
_TAGS: Final = {"f": "b", "b": "i"}
"""Feathers and bones, which are the beak, the legs and the eye."""
_WIND: Final = str.maketrans("\\|/", "|/\\")

_LEVELS: Final = " ░▒▓█"
_LINES: Final = 7
_LENGTH: Final = 162
"""After this many columns, the waves start again without a seam."""


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Night:
    """A kiwi in the grass, in layers. The bird is HTML, not text."""

    stars: tuple[str, ...]
    moon: str
    grass: tuple[str, ...]
    """Without and with wind."""
    poses: tuple[str, ...]
    """Four for walking and two for pecking, first to the right and
    then to the left."""


@functools.cache
def draw_night() -> Night:
    """Returns the scene of the theme `kiwi`."""
    scene = json.loads(_KIWI.read_text("utf-8"))
    grass = "\n".join(scene["grass"])
    return Night(
        stars=tuple(map("\n".join, scene["stars"])),
        moon="\n".join(scene["moon"]),
        grass=(grass, grass.translate(_WIND)),
        poses=tuple(map(_colour, [*scene["right"], *scene["left"]])),
    )


@functools.cache
def draw_waves() -> str:
    """Returns the waves of the theme `bitmap`."""
    turn = 2 * math.pi / _LENGTH
    heights = [
        3.2 + 2.3 * math.sin(3 * turn * x) + 1.1 * math.sin(4 * turn * x + 2)
        for x in range(_LENGTH)
    ]
    # The deeper it is, the darker it gets.
    return "\n".join(
        "".join(
            _LEVELS[max(0, min(len(_LEVELS) - 1, math.ceil(height - line)))]
            for height in heights
        )
        for line in reversed(range(_LINES))
    )


def _colour(pose: Mapping[str, list[str]]) -> str:
    lines = []
    for text, colours in zip(pose["lines"], pose["colours"], strict=True):
        line = ""
        signs = zip(text, colours, strict=True)
        for colour, run in itertools.groupby(signs, lambda sign: sign[1]):
            part = html.escape("".join(sign for sign, _ in run))
            tag = _TAGS.get(colour)
            line += f"<{tag}>{part}</{tag}>" if tag else part
        lines.append(line)
    return "\n".join(lines)
