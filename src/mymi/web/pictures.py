"""Draws the pictures that people see when somebody shares a link."""

from collections.abc import Iterator, Mapping, Sequence
import contextlib
import dataclasses
import io
import itertools
import pathlib
from typing import Final

from PIL import Image
from PIL import ImageDraw
from PIL import ImageFont

from mymi.render import letters

_SIZE: Final = (1200, 630)
_MARGIN: Final = 80
_WIDTH: Final = _SIZE[0] - 2 * _MARGIN

_FONTS: Final = pathlib.Path(__file__).parent / "static" / "fonts"
# Every file has other letters. The first one with a letter draws it.
_FILES: Final = tuple(
    f"fira-code-{part}-wght-normal.woff2"
    for part in (
        "latin",
        "latin-ext",
        "greek",
        "cyrillic",
        "symbols2",
        "extra",
    )
)
_NO_LETTER: Final = "\uffff"
_LETTER: Final = 0.6
"""How wide a letter is, compared with its size."""


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Words:
    """What stands on a picture."""

    title: str
    date: str = ""
    topic: str = ""
    blog: str = ""
    art: letters.Art | None = None


class _Pen:
    """Writes with one size and weight, in all alphabets there are."""

    def __init__(
        self, size: int, weight: int, files: Sequence[str] = ()
    ) -> None:
        self.size = size
        self._files = (*files, *_FILES)
        self._weight = weight
        self._open: list[ImageFont.FreeTypeFont] = []
        self._found: dict[str, ImageFont.FreeTypeFont | None] = {}

    def split(self, text: str) -> Iterator[tuple[ImageFont.FreeTypeFont, str]]:
        """Cuts a text where the font changes.

        Letters that no font has are left out.
        """
        for font, signs in itertools.groupby(text, self._find):
            if font:
                yield font, "".join(signs)

    def measure(self, text: str) -> float:
        return sum(font.getlength(run) for font, run in self.split(text))

    def _find(self, sign: str) -> ImageFont.FreeTypeFont | None:
        if sign not in self._found:
            self._found[sign] = next(
                (font for font in self._fonts() if _has(font, sign)), None
            )
        return self._found[sign]

    def _fonts(self) -> Iterator[ImageFont.FreeTypeFont]:
        # Most titles need only the first file.
        for index, name in enumerate(self._files):
            if index == len(self._open):
                # The other layout needs a library that small servers
                # don't have, and it joins letters such as "fi".
                font = ImageFont.truetype(
                    _FONTS / name,
                    self.size,
                    layout_engine=ImageFont.Layout.BASIC,
                )
                # A file without axes has only one weight.
                with contextlib.suppress(OSError):
                    font.set_variation_by_axes([self._weight])
                self._open.append(font)
            yield self._open[index]


def draw(
    words: Words, colours: Mapping[str, str], fonts: Sequence[str] = ()
) -> bytes:
    """Draws a picture for shared links.

    Args:
        words: What stands on it. A long title is cut.
        colours: The colours of the theme. See `themes.read_colours`.
        fonts: Files for the title. Fira Code has what they don't have.

    Returns:
        A PNG file with 1200 x 630 pixels.
    """
    picture = Image.new("RGB", _SIZE, colours["page"])
    # With "RGBA", colours that are see-through are mixed.
    canvas = ImageDraw.Draw(picture, "RGBA")
    top = float(_MARGIN)
    if words.art:
        top = _draw_letters(canvas, words.art.wide, top, colours) + 44
    small = _Pen(28, 450)
    if words.date:
        end = _write(
            canvas, small, (_MARGIN, top), words.date, colours["date"]
        )
        place = (end + _LETTER * small.size, top)
        _write(canvas, small, place, words.topic, colours["topic"])
        top += 52
    bottom = _SIZE[1] - _MARGIN - small.size
    pen, lines = _fit(words.title, bottom - 24 - top, fonts)
    for line in lines:
        _write(canvas, pen, (_MARGIN, top), line, colours["text"])
        top += pen.size * 1.25
    _write(canvas, small, (_MARGIN, bottom), words.blog, colours["quiet"])
    file = io.BytesIO()
    picture.save(file, "PNG", optimize=True)
    return file.getvalue()


def _draw_letters(
    canvas: ImageDraw.ImageDraw,
    drawing: letters.Drawing,
    top: float,
    colours: Mapping[str, str],
) -> float:
    """Draws big letters, and returns where they end."""
    pen = _Pen(min(18, int(_WIDTH / drawing.columns / _LETTER)), 600)
    step, height = pen.measure("x"), pen.size * 1.2
    # Not every theme has a soft colour behind the letters.
    behind = colours.get("behind")
    rows = zip(
        drawing.text.split("\n"), drawing.solid.split("\n"), strict=True
    )
    for line, solid in rows:
        for column, sign in enumerate(solid):
            if behind and sign == "x":
                left = _MARGIN + column * step
                canvas.rectangle(
                    (left, top, left + step - 1, top + height - 1),
                    behind,
                )
        _write(canvas, pen, (_MARGIN, top), line, colours["text"])
        top += height
    return top


def _write(
    canvas: ImageDraw.ImageDraw,
    pen: _Pen,
    place: tuple[float, float],
    text: str,
    colour: str,
) -> float:
    """Writes a line, and returns where it ends."""
    left, top = place
    for font, run in pen.split(text):
        canvas.text((left, top), run, colour, font)
        left += font.getlength(run)
    return left


def _fit(
    title: str, height: float, fonts: Sequence[str]
) -> tuple[_Pen, list[str]]:
    """Finds the biggest size at which a title fits."""
    for size in (72, 60, 50, 42):
        pen = _Pen(size, 700, fonts)
        lines = _wrap(pen, title)
        most = max(1, int(height / (size * 1.25)))
        if len(lines) <= most:
            return pen, lines
    return pen, [*lines[: most - 1], f"{lines[most - 1][:-1]}…"]


def _wrap(pen: _Pen, text: str) -> list[str]:
    """Breaks a text between words, or inside of very long ones."""
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".lstrip()
        if pen.measure(longer) <= _WIDTH:
            lines[-1] = longer
            continue
        if lines[-1]:
            lines.append("")
        for sign in word:
            if pen.measure(lines[-1] + sign) > _WIDTH:
                lines.append("")
            lines[-1] += sign
    return lines


def _has(font: ImageFont.FreeTypeFont, sign: str) -> bool:
    """Whether a font can draw a letter, and not only an empty box."""
    # Some fonts draw nothing for a missing letter, like for a space.
    missing = bytes(font.getmask(_NO_LETTER))
    return sign.isspace() or bytes(font.getmask(sign)) != missing
