"""Reads the first line of a code block: a language and options."""

from collections.abc import Collection
import dataclasses
import html
import re
from typing import Final

from mymi import errors

_OPTION: Final = re.compile(r'([\w-]+)(?:=(?:"([^"]*)"|(\S*)))?(?:\s+|$)')


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Fence:
    """A code block of a post."""

    language: str
    options: dict[str, str]
    """An option without a value, such as `step`, is an empty text."""
    text: str

    def allow(self, *known: str) -> None:
        """Refuses all other options.

        Raises:
            errors.MistakeError: There is an option that isn't known.
        """
        for name in self.options:
            if name not in known:
                raise errors.MistakeError(
                    errors.unknown("option", name, known, _list(known))
                )

    def caption(self) -> str:
        """Returns the text below the block as HTML, if there is one."""
        text = self.options.get("caption")
        return f'<p class="caption">{html.escape(text)}</p>\n' if text else ""


def parse(info: str, text: str) -> Fence:
    """Splits the first line of a code block into its parts.

    Raises:
        errors.MistakeError: The options can't be read.
    """
    language, _, rest = info.strip().partition(" ")
    options = {}
    rest = rest.strip()
    while rest:
        match = _OPTION.match(rest)
        if not match:
            raise errors.MistakeError(
                f"this can't be read: {rest}. Options look like "
                'title="bot.py"'
            )
        options[match[1]] = match[2] or match[3] or ""
        rest = rest[match.end() :]
    return Fence(language=language.lower(), options=options, text=text)


def _list(names: Collection[str]) -> str:
    return f"The options are: {', '.join(names)}"
