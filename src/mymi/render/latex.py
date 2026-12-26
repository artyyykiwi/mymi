"""Typesets formulas with KaTeX, on the server."""

import pathlib
import re
from typing import Final, Self

import py_mini_racer

from mymi import errors
from mymi import models

_KATEX: Final = pathlib.Path(__file__).parent / "katex/katex.min.js"

_DRAW: Final = """
const unseen = "#mistake";

function refuse({command}) {
  // Links and pictures in a formula. KaTeX would show their name in red.
  const error = new Error(`${command} is not possible here`);
  error.command = command;
  throw error;
}

function draw(source, block) {
  const options = {
    displayMode: block, strict: "ignore", trust: refuse, errorColor: unseen,
  };
  try {
    const html = katex.renderToString(source, options);
    if (!html.includes(unseen)) return {html};
    return {mistake: "a part of it can't be shown", position: 0};
  } catch (error) {
    const place = error.position ?? source.indexOf(error.command);
    return {mistake: String(error.message), position: Math.max(0, place)};
  }
}
"""

# KaTeX writes, for example: KaTeX parse error: Undefined control
# sequence: \\foo at position 1: \\f̲o̲o̲
_NOISE: Final = re.compile(
    r"^KaTeX parse error: | at (position \d+|end of input): .*", re.DOTALL
)
_MATHML: Final = re.compile(r"<math.*</math>", re.DOTALL)
_SOURCE: Final = re.compile(r"<annotation.*?</annotation>", re.DOTALL)


class Latex:
    """Turns formulas into HTML.

    Use it in a `with` block. It starts a JavaScript engine for the
    first formula, and Python may hang at the end if that stays open.
    """

    def __init__(self) -> None:
        """Doesn't start the engine yet."""
        self._engine: py_mini_racer.MiniRacer | None = None

    def __enter__(self) -> Self:
        """Returns itself."""
        return self

    def __exit__(self, *_: object) -> None:
        """Stops the engine."""
        if self._engine:
            self._engine.close()
            self._engine = None

    def draw(self, source: str, *, block: bool) -> models.Drawing:
        """Typesets a formula.

        Args:
            source: The formula, without the dollar signs around it.
            block: Whether it stands on its own line.

        Raises:
            errors.MistakeError: KaTeX can't read it.
        """
        if self._engine is None:
            self._engine = py_mini_racer.MiniRacer()
            self._engine.eval(_KATEX.read_text("utf-8"))
            self._engine.eval(_DRAW)
        result = self._engine.call("draw", source, block)
        if "mistake" in result:
            reason = _NOISE.sub("", result["mistake"])
            position = int(result["position"])
            raise errors.MistakeError(
                f"this formula has a mistake: {reason}",
                line=source.count("\n", 0, position),
            )
        html: str = result["html"]
        # KaTeX writes every formula twice: once for eyes, with styles,
        # and once as MathML for screen readers. Feeds get the second.
        mathml = _MATHML.search(html)
        feed = _SOURCE.sub("", mathml[0]) if mathml else ""
        return models.Drawing(html=html, feed=feed)
