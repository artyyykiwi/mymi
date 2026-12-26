"""Makes the big letters of the themes `ascii` and `printout`.

    uv run tools/letters.py archivo.woff2 fira-code.woff2

Both files are variable fonts, from https://fontsource.org. Archivo
needs the axes for weight and width. The letters are saved in the
package, so the blog doesn't need the fonts for them.
"""

import json
import math
import pathlib
import sys
from typing import Final

from PIL import Image
from PIL import ImageDraw
from PIL import ImageFont

import shapes

_GOAL: Final = (
    pathlib.Path(__file__).parents[1] / "src/mymi/render/letters.json"
)
_LETTERS: Final = (
    "abcdefghijklmnopqrstuvwxyz0123456789.,:;!?'\"-_+=*/\\()[]<>&#@%$~^"
)
_SIZE: Final = 158
_AXES: Final = [800.0, 125.0]
"""Extra bold and expanded."""
_ROWS: Final = 16


def _draw(letter: str, face: ImageFont.FreeTypeFont) -> Image.Image:
    width, height = shapes.CELL
    columns = math.ceil(face.getlength(letter) / width)
    image = Image.new("L", (columns * width, _ROWS * height))
    ImageDraw.Draw(image).text((0, 0), letter, 255, face)
    return image


def main(archivo: str, fira_code: str) -> None:
    """Draws all letters and saves them."""
    face = ImageFont.truetype(archivo, _SIZE)
    face.set_variation_by_axes(_AXES)
    known = shapes.Shapes(pathlib.Path(fira_code))
    letters = {}
    for letter in _LETTERS:
        drawing = known.draw(_draw(letter, face))
        letters[letter] = {"lines": drawing.lines, "solid": drawing.solid}
    text = json.dumps(letters, ensure_ascii=False, indent=1)
    _GOAL.write_text(text + "\n", "utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
