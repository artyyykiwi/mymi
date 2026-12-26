"""What each theme shows, besides its style file."""

import dataclasses
import pathlib
import re
from typing import Final, Literal

STYLES: Final = pathlib.Path(__file__).parent / "static" / "themes"
"""The folder with one style file for each theme."""

_COLOUR: Final = re.compile(r"--([a-z-]+): (#[0-9A-F]{6,8});")


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Theme:
    """The parts of a page that a style file can't add by itself."""

    letters: Literal["", "flow", "print"] = ""
    """How the big letters move, if there are any."""
    cards: bool = True
    """Whether posts can be cards, with a drawing on the home page."""
    scene: Literal["", "night", "waves"] = ""
    """The template with what moves on the home page, if any."""
    fonts: tuple[str, ...] = ()
    """Files for the titles of shared pictures, besides Fira Code."""


THEMES: Final = {
    "ascii": Theme(letters="flow"),
    "simple": Theme(
        cards=False,
        fonts=(
            "atkinson-hyperlegible-next-latin-wght-normal.woff2",
            "atkinson-hyperlegible-next-latin-ext-wght-normal.woff2",
        ),
    ),
    "printout": Theme(
        letters="print",
        fonts=(
            "courier-prime-latin-700-normal.woff2",
            "courier-prime-latin-ext-700-normal.woff2",
        ),
    ),
    "kiwi": Theme(
        scene="night",
        fonts=(
            "m-plus-1-code-latin-wght-normal.woff2",
            "m-plus-1-code-latin-ext-wght-normal.woff2",
        ),
    ),
    "bitmap": Theme(
        scene="waves",
        fonts=(
            "pixelify-sans-latin-wght-normal.woff2",
            "pixelify-sans-latin-ext-wght-normal.woff2",
        ),
    ),
}
"""All themes. Each has a file with the same name in `static/themes`."""


def read_colours(name: str) -> dict[str, str]:
    """Reads the colours of a theme from its style file.

    Args:
        name: The name of the theme.

    Returns:
        Colours such as `#090403`, by the name of their variable, such
        as `page`.
    """
    style = (STYLES / f"{name}.css").read_text("utf-8")
    variables = style.partition(":root {")[2].partition("}")[0]
    return dict(_COLOUR.findall(variables))
