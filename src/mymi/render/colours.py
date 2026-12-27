"""Colours the code in posts."""

import html
from typing import Final

import pygments
import pygments.formatters
import pygments.lexers
import pygments.util

from mymi import errors
from mymi import models
from mymi.render import diagrams
from mymi.render import fences

_FORMATTER: Final = pygments.formatters.HtmlFormatter(nowrap=True)


def draw(fence: fences.Fence) -> models.Drawing:
    """Turns a code block into HTML.

    Raises:
        errors.MistakeError: The block has an option that doesn't exist.
    """
    fence.allow("title", "caption")
    warnings: list[str] = []
    lexer = _find_lexer(fence.language, warnings)
    code = pygments.highlight(fence.text, lexer, _FORMATTER)
    title = html.escape(fence.options.get("title", ""))
    plain = f"<pre><code>{html.escape(fence.text)}</code></pre>\n"
    return models.Drawing(
        html=(
            '<figure class="code" x-data="copy">\n'
            f"<figcaption><span>{title}</span>"
            '<button type="button" x-bind="button" hidden>copy</button>'
            "</figcaption>\n"
            f'<pre tabindex="0"><code x-ref="code">{code}</code></pre>\n'
            f"{fence.caption()}</figure>\n"
        ),
        feed=(f"<p>{title}</p>\n" if title else "") + plain + fence.caption(),
        warnings=tuple(warnings),
    )


def _find_lexer(
    language: str, warnings: list[str]
) -> pygments.lexers.TextLexer:
    if language:
        try:
            return pygments.lexers.get_lexer_by_name(language, stripnl=False)
        except pygments.util.ClassNotFound:
            known = [
                *diagrams.KINDS,
                *(
                    name
                    for lexer in pygments.lexers.get_all_lexers()
                    for name in lexer[1]
                ),
            ]
            warnings.append(
                errors.unknown(
                    "language",
                    language,
                    known,
                    "It is shown without colours",
                )
            )
    return pygments.lexers.TextLexer(stripnl=False)
