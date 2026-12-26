"""Mistakes that the owner of a blog can fix, and how to word them."""

from collections.abc import Iterable
import difflib


class BlogError(Exception):
    """Something is wrong with the blog, not with mymi.

    The text says what is wrong, where, and what to do about it. The
    command line shows it as one line, without a traceback.
    """


class MistakeError(Exception):
    """Something is wrong in a part of a post.

    Whoever reads the whole post turns it into a `models.Problem`, with
    the name of the file.
    """

    def __init__(self, text: str, line: int = 0) -> None:
        """Remembers the line, counted from the start of the part."""
        super().__init__(text)
        self.line = line


def closest(name: str, known: Iterable[str]) -> str | None:
    """Returns the name that was probably meant, if there is one."""
    names = {word.casefold(): word for word in known}
    close = difflib.get_close_matches(name.casefold(), names, n=1)
    return names[close[0]] if close else None


def unknown(kind: str, name: str, known: Iterable[str], otherwise: str) -> str:
    """Says that a name doesn't exist, and suggests the closest one.

    Args:
        kind: What the name should be, such as `theme`.
        name: What was written.
        known: The names that exist.
        otherwise: What to say if nothing is close.
    """
    close = closest(name, known)
    hint = f"Did you mean '{close}'?" if close else otherwise
    return f"there is no {kind} called {name!r}. {hint}"
