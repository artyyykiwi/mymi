"""Mistakes that the owner of a blog can fix, and how to word them."""

from collections.abc import Iterable
import difflib


class BlogError(Exception):
    """Something is wrong with the blog, not with mymi.

    The text says what is wrong, where, and what to do about it. The
    command line shows it as one line, without a traceback.
    """


def unknown(kind: str, name: str, known: Iterable[str], otherwise: str) -> str:
    """Says that a name doesn't exist, and suggests the closest one.

    Args:
        kind: What the name should be, such as `theme`.
        name: What was written.
        known: The names that exist.
        otherwise: What to say if nothing is close.
    """
    names = {word.casefold(): word for word in known}
    close = difflib.get_close_matches(name.casefold(), names, n=1)
    hint = f"Did you mean '{names[close[0]]}'?" if close else otherwise
    return f"there is no {kind} called {name!r}. {hint}"
