"""Draws the `mermaid`, `ascii` and `frames` blocks of posts as text."""

import dataclasses
import datetime as dt
import html
import importlib
import re
from typing import Final

import termaid
import termaid.output.styled
import termaid.utils

from mymi import errors
from mymi import models
from mymi.render import fences

_WIDE: Final = 90
"""More columns than this would be hard to read next to the headings."""
_NARROW: Final = (44, 50, 56)
"""Columns for phones. More make the letters smaller."""
_SPEEDS: Final = range(1, 11)

_CLASSES: Final = {
    "arrow": "arrow",
    "edge": "edge",
    "edge_label": "words",
    "node": "box",
    "section": "box",
    "sectionfg": "box",
    "subgraph": "group",
    "subgraph_label": "group",
}
"""The styles of termaid, without their numbers, as CSS classes."""

_FLOWCHART: Final = re.compile(r"\s*(?:flowchart|graph)\b")
_SIDEWAYS: Final = re.compile(
    r"^(\s*(?:flowchart|graph)\s+)(LR|RL)\b", re.MULTILINE
)
_FLOWCHART_PARTS: Final = re.compile(
    r"""
    %%.* | "[^"]*" | \|[^|\n]*\| | @\{[^}]*\}  # Any bracket is fine here.
    | (?P<flag>\w>)  # Opens the shape in A>text].
    | (?P<sign>["()\[\]{}\n])
    """,
    re.VERBOSE,
)
_PAIRS: Final = {")": "(", "]": "[", "}": "{"}
_LOOSE_ARROW: Final = re.compile(
    r"""
    \s*<?(?:--|==|-\.|~~~).*  # Nothing before it, or nothing after it.
    | .*(?:--[->ox]|-\.+->?|==[=>]|~~~)\s*(?:\|[^|]*\|)?\s*;?\s*
    """,
    re.VERBOSE,
)
_TITLE_BLOCK: Final = re.compile(r"\s*---[ \t]*\n.*?\n---[ \t]*\n", re.DOTALL)
_DAY: Final = re.compile(r"\b\d{4}-\d\d-\d\d\b")

_CARELESS: Final = (
    "architecture",
    "gantt",
    "journey",
    "packet",
    "stateDiagram",
    "treemap",
    "xychart",
)
"""Kinds where termaid leaves out lines, and says nothing about it."""
_NO_CONTENT: Final = re.compile(
    r"""
    $ | %% | --$ | [{}\]] | acc(?:Title|Descr) | title\b | section\b
    | (?:direction|note|end|state|class|classDef|style|click)\b
    | (?:dateFormat|axisFormat|tickInterval|todayMarker|weekend)\b
    | (?:excludes|includes|vert|[xy]-axis|group|junction)\b
    """,
    re.VERBOSE | re.IGNORECASE,
)
"""Lines that a drawing can look the same without."""
_HARMLESS: Final = ("Unsupported directive", "Direction inside")
"""Colours and such, which the theme decides."""

_MARK: Final = re.compile(r"\[\[(.+?)\]\](?!\])")
_COLOURED: Final = re.compile(
    r"""
    (?P<arrow> (?<!\S)[v^](?!\S) )
    | (?P<number> \d+(?:[.,]\d+)* )
    # Words. At the end of one, `_` is a line.
    | (?P<box> WORD(?:[ ]WORD)* )
    """.replace("WORD", r"[^\W\d_][^\W_]*(?:_+[^\W_]+)*"),
    re.VERBOSE,
)
"""What has a colour in a picture, by the names of the CSS classes."""
_CAPTION: Final = "> "
_NEXT_FRAME: Final = "---"


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class _Picture:
    """Something drawn with characters."""

    html: str
    text: str
    columns: int


def draw_mermaid(fence: fences.Fence) -> models.Drawing:
    """Draws a Mermaid diagram, for wide screens and for phones.

    Raises:
        errors.MistakeError: It can't be drawn, or not as it was meant.
    """
    fence.allow("alt", "caption")
    _check_mermaid(fence.text)
    wide = _render(fence.text, _WIDE)
    pictures = [wide]
    if wide.columns > _NARROW[0]:
        narrow = _render_narrow(fence.text, wide)
        if narrow.columns < wide.columns:
            pictures.append(narrow)
    alt = fence.options.get("alt", "a diagram")
    source = html.escape(fence.text)
    drawn = "".join(
        _write(picture, alt, name if len(pictures) > 1 else "")
        for picture, name in zip(pictures, ("wide", "narrow"), strict=False)
    )
    return models.Drawing(
        html=(
            f'<figure class="drawing">\n{drawn}'
            "<details>\n<summary>show the mermaid source</summary>\n"
            f"<pre><code>{source}</code></pre>\n</details>\n"
            f"{_write_caption(fence)}</figure>\n"
        ),
        feed=f"<pre>{html.escape(wide.text)}</pre>\n{fence.caption()}",
    )


def draw_ascii(fence: fences.Fence) -> models.Drawing:
    """Shows a picture made of characters.

    Raises:
        errors.MistakeError: A `[[` or `]]` stands alone.
    """
    fence.allow("alt", "caption")
    picture = _read_picture(_split_lines(fence.text), 1)
    alt = fence.options.get("alt", "a picture made of text")
    return models.Drawing(
        html=(
            f'<figure class="drawing">\n{_write(picture, alt)}'
            f"{_write_caption(fence)}</figure>\n"
        ),
        feed=f"<pre>{html.escape(picture.text)}</pre>\n{fence.caption()}",
    )


def draw_frames(fence: fences.Fence) -> models.Drawing:
    """Shows an animation. Without JavaScript, that is its last frame.

    Raises:
        errors.MistakeError: An option or a frame is wrong.
    """
    fence.allow("fps", "play", "step", "alt", "caption")
    frames = _split_frames(fence.text)
    alt = fence.options.get("alt", "an animation made of text")
    if "step" in fence.options:
        wrong = [name for name in ("fps", "play") if name in fence.options]
        if wrong:
            raise errors.MistakeError(
                f"with 'step', the reader sets the pace. Remove {wrong[0]!r}"
            )
        speed, button = "data-step", "next step"
    else:
        fps = fence.options.get("fps", "4")
        if fps not in map(str, _SPEEDS):
            raise errors.MistakeError(
                f"'fps' has to be a number from {_SPEEDS[0]} to "
                f"{_SPEEDS[-1]}, not {fps!r}"
            )
        speed = f'data-fps="{fps}"'
        button = html.escape(fence.options.get("play") or "play")
    # All frames get the size of the largest, so that nothing jumps.
    columns = max(picture.columns for picture, _ in frames)
    *_, (last, caption) = frames
    longest = max((words for _, words in frames), key=len)
    drawn = "\n".join(
        f'<pre data-caption="{html.escape(words)}"'
        f"{'' if picture is last else ' hidden'}>{picture.html}</pre>"
        for picture, words in frames
    )
    return models.Drawing(
        html=(
            f'<figure class="drawing" x-data="frames" {speed}>\n'
            f'<div class="frames" role="img" aria-label="{html.escape(alt)}"'
            f' style="--columns: {columns}">\n{drawn}\n</div>\n'
            f'<figcaption>\n<div data-longest="{html.escape(longest)}">'
            '<p x-ref="caption" aria-live="polite">'
            f"{html.escape(caption)}</p></div>\n"
            f"{fence.caption()}</figcaption>\n"
            f'<button type="button" x-bind="button" hidden>{button}</button>\n'
            "</figure>\n"
        ),
        feed=(
            f"<pre>{html.escape(last.text)}</pre>\n"
            f"<p>{html.escape(caption)}</p>\n{fence.caption()}"
        ),
    )


KINDS: Final = {
    "mermaid": draw_mermaid,
    "ascii": draw_ascii,
    "frames": draw_frames,
}
"""The languages of code blocks that are drawings."""


def _write(picture: _Picture, alt: str, name: str = "") -> str:
    kind = f' class="{name}"' if name else ""
    return (
        f'<pre{kind} role="img" aria-label="{html.escape(alt)}" '
        f'style="--columns: {picture.columns}">{picture.html}</pre>\n'
    )


def _write_caption(fence: fences.Fence) -> str:
    caption = fence.caption()
    return f"<figcaption>\n{caption}</figcaption>\n" if caption else ""


# Mermaid


def _check_mermaid(source: str) -> None:
    """Finds what termaid would leave out or draw as if it were fine."""
    # The block with a title at the top is something else. Without its
    # text, but with its lines, the numbers of the other lines stay.
    source = _TITLE_BLOCK.sub(
        lambda block: "\n" * block[0].count("\n"), source, count=1
    )
    reason = termaid.type_problem(source)
    if reason:
        reason = reason.replace("termaid does not", "mymi can't").rstrip(".")
        raise errors.MistakeError(reason, line=_find(source, source.split()))
    if _FLOWCHART.match(_skip_comments(source)):
        _check_brackets(source)
        _check_arrows(source)
        for name in termaid.parse(source).nodes:
            if " " in name:
                raise errors.MistakeError(
                    f"this line of the diagram can't be read: {name}",
                    line=_find(source, [name]),
                )
    if _skip_comments(source).lstrip().startswith(_CARELESS):
        _check_every_line(source)
    # Only this function knows about ignored lines. The version of
    # termaid is fixed, so it stays where it is.
    for warning in termaid._warnings(source):  # noqa: SLF001
        if not warning.startswith(_HARMLESS):
            lines = [line.strip() for line in _split_lines(source)]
            named = [line for line in lines if line and line in warning]
            raise errors.MistakeError(
                f"this diagram has a mistake: {warning}",
                line=_find(source, sorted(named, key=len, reverse=True)),
            )


def _split_lines(text: str) -> list[str]:
    """Counts lines like the rest of the post, unlike `splitlines`."""
    return text.removesuffix("\n").split("\n")


def _skip_comments(source: str) -> str:
    lines = _split_lines(source)
    return "\n".join(
        line for line in lines if not line.lstrip().startswith("%%")
    )


def _check_brackets(source: str) -> None:
    """Refuses brackets and quotes of a flowchart that stay open."""
    opened: list[tuple[str, int]] = []
    line = 1
    for part in _FLOWCHART_PARTS.finditer(source + "\n"):
        sign = part["sign"]
        if sign == '"' or (sign == "\n" and opened):
            name, where = ('"', line) if sign == '"' else opened[-1]
            raise errors.MistakeError(f"this {name} is never closed", where)
        if sign in _PAIRS:
            if not opened or opened.pop()[0] != _PAIRS[sign]:
                raise errors.MistakeError(
                    f"there is no {_PAIRS[sign]} for this {sign}", line
                )
        elif sign and sign != "\n":
            opened.append((sign, line))
        elif part["flag"] and not opened:
            opened.append(("[", line))
        line += part[0].count("\n")


def _check_arrows(source: str) -> None:
    """Refuses arrows of a flowchart with only one end."""
    for number, line in enumerate(_split_lines(source), start=1):
        if not line.lstrip().startswith("%%") and _LOOSE_ARROW.fullmatch(line):
            raise errors.MistakeError(
                f"this arrow needs something on both sides: {line.strip()}",
                number,
            )


def _check_every_line(source: str) -> None:
    """Refuses lines that termaid ignored without a word.

    Such a line changes nothing: neither if it goes away, nor if it is
    the only one.
    """
    lines = _split_lines(source)
    first = next(
        number
        for number, line in enumerate(lines)
        if line.lstrip().startswith(_CARELESS)
    )
    whole, nothing = _understand(lines), _understand([lines[first]])
    for number, line in enumerate(lines[first + 1 :], start=first + 1):
        if _NO_CONTENT.match(line.strip()):
            continue
        if (
            _understand([*lines[:number], *lines[number + 1 :]]) == whole
            and _understand([lines[first], line]) == nothing
        ):
            raise errors.MistakeError(
                f"this line of the diagram can't be read: {line.strip()}",
                number + 1,
            )
        for day in _DAY.findall(line):
            _check_day(day, number + 1)


def _understand(lines: list[str]) -> object:
    """Returns what termaid understood, before it draws anything."""
    # Like the warnings below, there is no public way to ask for this.
    source = "\n".join(lines)
    _, text = termaid._source_text(source, partial=False)  # noqa: SLF001
    if text is None:
        return None
    for keyword, module, function in termaid._PARSERS:  # noqa: SLF001
        if text.startswith(keyword):
            parser = importlib.import_module(f"termaid.parser.{module}")
            return getattr(parser, function)(text)
    return termaid._parse_graph(text)  # noqa: SLF001


def _check_day(day: str, line: int) -> None:
    try:
        dt.date.fromisoformat(day)
    except ValueError:
        raise errors.MistakeError(f"there is no day {day}", line) from None


def _find(source: str, words: list[str]) -> int:
    """Returns the line of the first word, counted from the fence."""
    place = source.find(words[0]) if words else -1
    return source.count("\n", 0, place) + 1 if place >= 0 else 0


def _render_narrow(source: str, wide: _Picture) -> _Picture:
    """Draws a diagram for phones, if possible without cutting words."""
    upright = _SIDEWAYS.sub(r"\1TB", source, count=1)
    words = set(re.findall(r"\w+", wide.text))
    choices = []
    for columns in _NARROW:
        pictures = [_render(text, columns) for text in (upright, source)]
        # The first one wins if both fit.
        pictures.sort(key=lambda picture: max(picture.columns, columns))
        for picture in pictures:
            is_whole = words <= set(re.findall(r"\w+", picture.text))
            if is_whole and picture.columns <= columns:
                return picture
        choices += pictures
    return choices[0]


def _render(source: str, columns: int) -> _Picture:
    """Draws a diagram, in this many columns if that is possible."""

    def draw(
        *, gap: int = 4, padding_x: int = 4, max_label_width: int | None = None
    ) -> termaid.output.styled.StyledDocument:
        return termaid.render_styled(
            source,
            gap=gap,
            padding_x=padding_x,
            max_label_width=max_label_width,
        )

    try:
        drawn: termaid.output.styled.StyledDocument = (
            termaid.utils.fit_to_width(
                draw, draw(), columns, plain=_read_plain
            )
        )
    except Exception as error:
        # Whatever happened there, the diagram is what can be changed.
        raise errors.MistakeError(
            f"this diagram can't be drawn: {error}"
        ) from error
    lines = [
        "".join(_colour(part["text"], part["style"]) for part in line)
        for line in drawn["lines"]
    ]
    text = _read_plain(drawn)
    if not text.strip():
        raise errors.MistakeError("there is nothing in this diagram")
    # An empty line at the top or the end is only a gap on the page.
    filled = [bool(line.strip()) for line in text.split("\n")]
    first, last = filled.index(True), len(filled) - filled[::-1].index(True)
    text = "\n".join(text.split("\n")[first:last])
    return _Picture(
        html="\n".join(line.rstrip() for line in lines[first:last]),
        text=text,
        columns=termaid.utils.max_line_width(text),
    )


def _read_plain(drawn: termaid.output.styled.StyledDocument) -> str:
    return "\n".join(
        "".join(part["text"] for part in line).rstrip()
        for line in drawn["lines"]
    )


def _colour(text: str, style: str) -> str:
    name = _CLASSES.get(style.partition(":")[0])
    escaped = html.escape(text)
    if not name or not text.strip():
        return escaped
    return f'<span class="{name}">{escaped}</span>'


# Pictures and animations


def _colour_words(text: str) -> str:
    """Gives words, numbers and arrowheads a colour, but not lines."""
    parts = []
    end = 0
    for found in _COLOURED.finditer(text):
        parts.append(html.escape(text[end : found.start()]))
        parts.append(f'<span class="{found.lastgroup}">{found[0]}</span>')
        end = found.end()
    return "".join(parts) + html.escape(text[end:])


def _read_picture(lines: list[str], first_line: int) -> _Picture:
    """Turns what is between `[[` and `]]` into marks."""
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    drawn = []
    plain = []
    for number, line in enumerate(lines, first_line):
        # Every second part was between brackets.
        parts = _MARK.split(line.expandtabs(4).rstrip())
        for alone in ("[[", "]]"):
            if any(alone in part for part in parts[::2]):
                other = {"[[": "]]", "]]": "[["}[alone]
                raise errors.MistakeError(
                    f"there is no {other} for this {alone}", number
                )
        plain.append("".join(parts))
        parts[::2] = map(_colour_words, parts[::2])
        parts[1::2] = [
            f"<mark>{html.escape(part)}</mark>" for part in parts[1::2]
        ]
        drawn.append("".join(parts))
    text = "\n".join(plain)
    if not text.strip():
        raise errors.MistakeError("there is nothing in this drawing")
    return _Picture(
        html="\n".join(drawn),
        text=text,
        columns=termaid.utils.max_line_width(text),
    )


def _split_frames(text: str) -> list[tuple[_Picture, str]]:
    """Returns every frame with its caption."""
    frames = []
    picture: list[str] = []
    caption: list[str] = []
    first_line = 1
    for number, line in enumerate([*_split_lines(text), _NEXT_FRAME], 1):
        if line.rstrip() == _NEXT_FRAME:
            if not any(map(str.strip, picture)):
                raise errors.MistakeError("this frame is empty", first_line)
            drawn = _read_picture(picture, first_line)
            frames.append((drawn, " ".join(caption)))
            picture, caption, first_line = [], [], number + 1
        elif line.startswith(_CAPTION):
            caption.append(line.removeprefix(_CAPTION).strip())
        else:
            picture.append(line)
    return frames
