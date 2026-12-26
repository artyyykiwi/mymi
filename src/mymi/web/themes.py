"""What each theme shows, besides its style file."""

import dataclasses
from typing import Final, Literal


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
