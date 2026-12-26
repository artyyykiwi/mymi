"""What each theme shows, besides its style file."""

import dataclasses
import pathlib
import re
from typing import Final, Literal

_FILES: Final = pathlib.Path(__file__).parent / "static" / "themes"
_COLOUR: Final = re.compile(r"--([a-z-]+): (#[0-9A-F]{6,8});")


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Theme:
    """The parts of a page that a style file can't add by itself."""

    letters: Literal["", "flow", "print"] = ""
    """How the big letters move, if there are any."""
    cards: bool = True
    """Whether posts can be cards, with a drawing on the home page."""


THEMES: Final = {
    "ascii": Theme(letters="flow"),
    "simple": Theme(cards=False),
    "printout": Theme(letters="print"),
    "kiwi": Theme(),
    "bitmap": Theme(),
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
    style = (_FILES / f"{name}.css").read_text("utf-8")
    variables = style.partition(":root {")[2].partition("}")[0]
    return dict(_COLOUR.findall(variables))
