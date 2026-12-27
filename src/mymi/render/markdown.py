"""Turns the Markdown of a post into HTML, and collects mistakes."""

from collections.abc import Callable, Mapping, MutableMapping, Sequence
import html
import itertools
import re
from typing import Any, Final, Literal, Protocol
import unicodedata
import urllib.parse

import markdown_it
from markdown_it import renderer
from markdown_it.rules_core import state_core
from markdown_it.token import Token
from markdown_it.utils import OptionsDict
from mdit_py_plugins import amsmath
from mdit_py_plugins import deflist
from mdit_py_plugins import dollarmath
from mdit_py_plugins import footnote
from mdit_py_plugins import tasklists

from mymi import errors
from mymi import models
from mymi.render import fences

_WORDS_PER_MINUTE: Final = 225
_SUMMARY_LENGTH: Final = 160
_LONG_WORD: Final = 30
_NOTE: Final = re.compile(
    r"\[!(note|tip|important|warning|caution)\](?:\s+(.*))?", re.IGNORECASE
)
_LINKED_HEADINGS: Final = ("h2", "h3")
_FORMULAS: Final = (
    "amsmath",
    "math_block",
    "math_inline",
    "math_inline_double",
)
"""What the plugins for LaTeX call formulas."""
_SIGNS: Final = ".,;:!?)"
"""No line may start with these after a formula."""
_LONG_FORMULA: Final = 30
"""Letters of LaTeX. A long one has to break somewhere on a phone."""
_ENVIRONMENT: Final = re.compile(r"[>\s]*\\begin\{([^}\s]*)\}")
_ANCHOR: Final = re.compile(
    r"""<[^>]*?\s(?:id|name)\s*=\s*["']?([^"'\s>]+)""", re.IGNORECASE
)
"""A part of a page in HTML, such as `<h2 id="start">`."""

type _Env = MutableMapping[str, Any]

type Draw = Callable[[fences.Fence], models.Drawing]
"""Turns a code block into HTML. Raises `errors.MistakeError`."""


class Typeset(Protocol):
    """Turns a formula into HTML."""

    def __call__(self, source: str, *, block: bool) -> models.Drawing:
        """Returns the HTML, or raises `errors.MistakeError`."""


class Places(Protocol):
    """Knows where links and pictures of a post lead."""

    def link(self, target: str) -> str:
        """Returns the address, or raises `errors.MistakeError`."""

    def picture(self, target: str) -> str:
        """Returns the address, or raises `errors.MistakeError`."""


class Markdown:
    """Reads the Markdown of posts."""

    def __init__(
        self,
        *,
        raw_html: bool,
        code: Draw,
        drawings: Mapping[str, Draw],
        formula: Typeset,
    ) -> None:
        """Sets up the parser.

        Args:
            raw_html: Whether HTML in a post stays HTML.
            code: Draws code blocks.
            drawings: Draws code blocks in these languages instead.
            formula: Typesets LaTeX.
        """
        self._code = code
        self._drawings = drawings
        self._formula = formula
        parser = markdown_it.MarkdownIt(
            "commonmark", {"html": raw_html}, renderer_cls=_Renderer
        )
        parser.enable(["table", "strikethrough"])
        parser.use(footnote.footnote_plugin, inline=False)
        parser.use(deflist.deflist_plugin)
        parser.use(tasklists.tasklists_plugin)
        # A formula doesn't start or end with a space, and no digit is
        # next to it. So "$5 or $10" stays money.
        parser.use(
            dollarmath.dollarmath_plugin,
            allow_labels=False,
            allow_space=False,
            allow_digits=False,
            double_inline=True,
        )
        parser.use(amsmath.amsmath_plugin)
        for name in _FORMULAS:
            parser.add_render_rule(name, _write_drawing)
        parser.core.ruler.before("inline", "notes", _find_notes)
        self._parser = parser

    def read(
        self, text: str, first_line: int, address: str, places: Places
    ) -> models.Document:
        """Reads one post.

        Args:
            text: The Markdown.
            first_line: The line of the file that the text starts at.
            address: The full address of the post, for feed readers.
            places: Knows the other pages and pictures of the blog.
        """
        env: dict[str, Any] = {}
        parsed = self._parser.parse(text, env)
        reader = _Reader(
            text.split("\n"),
            places,
            self._code,
            self._drawings,
            self._formula,
        )
        reader.read(parsed)
        _connect_parts(parsed)
        words = len(" ".join(reader.prose).split())

        def render(tokens: list[Token], env: _Env = env) -> str:
            options = self._parser.options
            return str(self._parser.renderer.render(tokens, options, env))

        # The first drawing of a post can get a place of its own.
        first = reader.first_drawing
        return models.Document(
            before=render(parsed[:first]),
            drawing="" if first is None else render(parsed[first : first + 1]),
            after="" if first is None else render(parsed[first + 1 :]),
            feed=render(parsed, {**env, "address": address}),
            text=" ".join(" ".join(reader.prose + reader.code).split()),
            summary=_shorten(" ".join(reader.paragraphs)),
            minutes=max(1, round(words / _WORDS_PER_MINUTE)),
            headings=tuple(reader.headings),
            anchors=tuple(reader.anchors),
            links=tuple(
                models.Link(line=first_line + line, href=href)
                for line, href in reader.links
            ),
            formulas=reader.formulas,
            problems=tuple(
                (first_line + line, kind, message)
                for line, kind, message in reader.problems
            ),
        )


class _Reader:
    """Walks through a parsed post once, before it becomes HTML.

    Line numbers in here start at 0 with the first line of the text.
    """

    def __init__(
        self,
        lines: Sequence[str],
        places: Places,
        code: Draw,
        drawings: Mapping[str, Draw],
        formula: Typeset,
    ) -> None:
        self.prose: list[str] = []
        self.paragraphs: list[str] = []
        self.code: list[str] = []
        self.headings: list[models.Heading] = []
        self.anchors: list[str] = []
        self.links: list[tuple[int, str]] = []
        self.first_drawing: int | None = None
        self.formulas = False
        self.problems: list[tuple[int, Literal["error", "warning"], str]] = []
        self._lines = lines
        self._places = places
        self._draw_code = code
        self._drawings = drawings
        self._typeset = formula

    def read(self, parsed: Sequence[Token]) -> None:
        before = None
        for index, token in enumerate(parsed):
            if token.type in {"fence", "code_block"}:
                drawn = self._read_fence(token)
                # One in a list has to stay there.
                if drawn and self.first_drawing is None and not token.level:
                    self.first_drawing = index
            elif token.type in _FORMULAS:
                self._read_formula(token, (token.map or [0])[0])
            elif token.type == "html_block":
                self.anchors += _ANCHOR.findall(token.content)
            elif token.type == "inline":
                text = self._read_inline(token)
                self.prose.append(text)
                if before and before.type == "paragraph_open":
                    self.paragraphs.append(text)
                if before and before.tag in _LINKED_HEADINGS:
                    self._add_heading(before, text)
            before = token

    def _add_heading(self, token: Token, text: str) -> None:
        name = _keep_words(text.lower())
        name = re.sub(r"\s+", "-", name.strip()) or "part"
        taken = {heading.id for heading in self.headings}
        address, number = name, 1
        while address in taken:
            number += 1
            address = f"{name}-{number}"
        token.attrs["id"] = address
        token.meta["name"] = text
        self.headings.append(
            models.Heading(level=int(token.tag[1]), id=address, text=text)
        )

    def _read_fence(self, token: Token) -> bool:
        """Says whether it is a drawing, and not code."""
        start, end = token.map or (0, 0)
        text = token.content
        draw = None
        try:
            fence = fences.parse(token.info, text)
            draw = self._drawings.get(fence.language)
            drawing = (draw or self._draw_code)(fence)
            if draw is None:
                self.code.append(text)
        except errors.MistakeError as error:
            draw = None
            self.problems.append((start + error.line, "error", str(error)))
            source = f"<pre><code>{html.escape(text)}</code></pre>\n"
            drawing = models.Drawing(
                html=f'<div class="mistake">{source}</div>\n', feed=source
            )
        for warning in drawing.warnings:
            self.problems.append((start, "warning", warning))
        last = self._lines[end - 1].strip("> \t") if end - 1 > start else ""
        if token.type == "fence" and not last.startswith(token.markup):
            message = (
                "this code block has no end. Add a line with "
                f"{token.markup} below it"
            )
            self.problems.append((start, "error", message))
        token.meta["drawing"] = drawing
        return draw is not None

    def _read_formula(self, token: Token, line: int) -> None:
        source = token.content
        try:
            drawing = self._typeset(source, block=token.type != "math_inline")
            self.formulas = True
        except errors.MistakeError as error:
            self.problems.append((line + error.line, "error", str(error)))
            text = f"<code>{html.escape(source)}</code>"
            drawing = models.Drawing(
                html=f'<span class="mistake">{text}</span>', feed=text
            )
        token.meta["drawing"] = drawing

    def _read_inline(self, token: Token) -> str:
        """Finds links and pictures, and returns the words."""
        words = []
        start, end = token.map or (0, 0)
        place = _Place(self._lines[start:end], start)
        for child in token.children or []:
            if child.type in {"softbreak", "hardbreak"}:
                words.append(" ")
            elif child.type == "link_open":
                target = str(child.attrs["href"])
                line = place.find(target)
                child.attrs["href"] = self._resolve(
                    self._places.link, target, line
                )
                self.links.append((line, str(child.attrs["href"])))
            elif child.type == "image":
                target = str(child.attrs["src"])
                child.attrs["src"] = self._resolve(
                    self._places.picture, target, place.find(target)
                )
            elif child.type in _FORMULAS:
                first = child.content.strip().partition("\n")[0]
                self._read_formula(child, place.find(first))
                if child.type == "math_inline_double":
                    place.find("$$")
                words.append(child.content)
            elif child.type == "html_inline":
                self.anchors += _ANCHOR.findall(child.content)
            elif child.type in {"text", "code_inline"}:
                words.append(child.content)
                if child.type == "text":
                    self._check_leftover(child.content, place)
        _keep_signs(token.children or [])
        return "".join(words)

    def _check_leftover(self, text: str, place: "_Place") -> None:
        """Finds LaTeX that stayed text, because something is wrong."""
        text = text.strip()
        if text == "$$":
            line = place.find(text)
            # In the middle of a line, it can be meant as it is.
            if self._lines[line].strip("> \t") == text:
                message = (
                    "this $$ stands alone. A formula is between two of them, "
                    "with an empty line above and below"
                )
                self.problems.append((line, "error", message))
        elif text.startswith("\\begin{"):
            line = place.find("\\begin{")
            if match := _ENVIRONMENT.match(self._lines[line]):
                message = _explain_environment(match[1])
                self.problems.append((line, "error", message))

    def _resolve(
        self, find: Callable[[str], str], target: str, line: int
    ) -> str:
        try:
            return find(target)
        except errors.MistakeError as error:
            self.problems.append((line, "error", str(error)))
            return target


class _Place:
    """Goes through a paragraph, and knows the line of what it finds.

    The parser only knows the line where the paragraph starts.
    """

    def __init__(self, lines: Sequence[str], first_line: int) -> None:
        self._text = "\n".join(lines)
        self._first_line = first_line
        self._end = 0

    def find(self, target: str) -> int:
        """Returns the line of the next place that has a text."""
        for text in (target, urllib.parse.unquote(target)):
            start = self._text.find(text, self._end)
            if start >= 0:
                self._end = start + len(text)
                break
        return self._first_line + self._text.count("\n", 0, self._end)


class _Renderer(renderer.RendererHTML):
    """Writes HTML. The names of the methods are the names of tokens.

    If `env` has an address, the HTML is for feed readers.
    """

    def fence(
        self,
        tokens: Sequence[Token],
        idx: int,
        options: OptionsDict,
        env: _Env,
    ) -> str:
        return _write_drawing(self, tokens, idx, options, env)

    def code_block(
        self,
        tokens: Sequence[Token],
        idx: int,
        options: OptionsDict,
        env: _Env,
    ) -> str:
        return _write_drawing(self, tokens, idx, options, env)

    def link_open(
        self, tokens: Sequence[Token], idx: int, _: OptionsDict, env: _Env
    ) -> str:
        href = _expand(str(tokens[idx].attrs["href"]), env)
        return f'<a href="{html.escape(href)}"{_title(tokens[idx])}>'

    def image(
        self,
        tokens: Sequence[Token],
        idx: int,
        options: OptionsDict,  # noqa: ARG002 - the parser gives it.
        env: _Env,
    ) -> str:
        token = tokens[idx]
        source = html.escape(_expand(str(token.attrs["src"]), env))
        words = html.escape(token.content)
        return (
            f'<img src="{source}" alt="{words}"{_title(token)} loading="lazy">'
        )

    def heading_open(
        self,
        tokens: Sequence[Token],
        idx: int,
        options: OptionsDict,
        env: _Env,
    ) -> str:
        start = self.renderToken(tokens, idx, options, env)
        place = tokens[idx].meta.get("place")
        if not place or "address" in env:
            return start
        return f'<header class="part">\n<p class="place">{place}</p>\n{start}'

    def heading_close(
        self, tokens: Sequence[Token], idx: int, _: OptionsDict, env: _Env
    ) -> str:
        # Before the end of a heading come its text and its start.
        start = tokens[idx - 2]
        address = start.attrs.get("id")
        link = ""
        if address and "address" not in env:
            name = html.escape(str(address))
            link = (
                f' <a class="anchor" href="#{name}" '
                'aria-label="link to this part">#</a>'
            )
        end = f"{link}</{tokens[idx].tag}>\n"
        if "place" not in start.meta or "address" in env:
            return end
        return (
            f'{end}<p class="switch">{start.meta["others"]}</p>\n</header>\n'
        )

    def table_open(self, *_: object) -> str:
        return '<div class="table" tabindex="0"><table>\n'

    def table_close(self, *_: object) -> str:
        return "</table></div>\n"

    def note_open(self, tokens: Sequence[Token], idx: int, *_: object) -> str:
        note = tokens[idx]
        return (
            f'<aside class="note note-{note.info}">\n'
            f'<p class="note-title">{html.escape(note.content)}</p>\n'
        )

    def note_close(self, *_: object) -> str:
        return "</aside>\n"


def _keep_signs(tokens: Sequence[Token]) -> None:
    """Gives the comma after a formula to the formula."""
    for formula, after in itertools.pairwise(tokens):
        if (
            formula.type == "math_inline"
            and len(formula.content) < _LONG_FORMULA
            and after.type == "text"
        ):
            rest = after.content.lstrip(_SIGNS)
            formula.meta["signs"] = after.content.removesuffix(rest)
            after.content = rest


def _connect_parts(parsed: Sequence[Token]) -> None:
    """Tells `##` headings their place, and which ones are beside."""
    parts = [
        token
        for token in parsed
        # One in a list or a quote doesn't start a new part of the post.
        if token.type == "heading_open" and token.tag == "h2"
        if not token.level
    ]
    if len(parts) == 1:
        return
    for number, part in enumerate(parts, start=1):
        others = ""
        if number > 1:
            address, name = _describe_heading(parts[number - 2])
            others += (
                f'<a href="#{address}" aria-label="previous part: {name}">'
                f"{name}</a>"
            )
        if number < len(parts):
            address, name = _describe_heading(parts[number])
            others += (
                f'<a class="next" href="#{address}"'
                f' aria-label="next part: {name}">{name}</a>'
            )
        part.meta["place"] = f"{number}/{len(parts)}"
        part.meta["others"] = others


def _describe_heading(token: Token) -> tuple[str, str]:
    """Returns the address and the text of a heading, for HTML."""
    address = str(token.attrs["id"])
    # A link needs a text, even if the heading has none.
    name = token.meta["name"].strip() or address
    return html.escape(address), html.escape(name)


def _write_drawing(
    _renderer: object,
    tokens: Sequence[Token],
    idx: int,
    _options: OptionsDict,
    env: _Env,
) -> str:
    """Writes what `_Reader` made of a code block or a formula."""
    drawing: models.Drawing = tokens[idx].meta["drawing"]
    signs = html.escape(tokens[idx].meta.get("signs", ""))
    if "address" in env:
        return drawing.feed + signs
    if signs:
        return f'<span class="with-signs">{drawing.html}{signs}</span>'
    return drawing.html


def _expand(address: str, env: _Env) -> str:
    """Makes an address full for feed readers, which are elsewhere."""
    if "address" not in env:
        return address
    return urllib.parse.urljoin(env["address"], address)


def _title(token: Token) -> str:
    title = token.attrs.get("title")
    return f' title="{html.escape(str(title))}"' if title else ""


def _shorten(text: str) -> str:
    """Returns the start of a text, up to the end of a word."""
    text = " ".join(text.split())
    if len(text) <= _SUMMARY_LENGTH:
        return text
    end = text.rfind(" ", 0, _SUMMARY_LENGTH)
    # Not every language has spaces between its words.
    if end < _SUMMARY_LENGTH - _LONG_WORD:
        end = _SUMMARY_LENGTH - 1
    return f"{text[:end].rstrip()}…"


def _keep_words(text: str) -> str:
    """Leaves out all signs that are not a part of a word."""
    kept = ""
    for sign in text:
        # Some languages write vowels as marks on the letter before.
        is_mark = unicodedata.category(sign).startswith("M")
        if re.match(r"[\w\s-]", sign) or (is_mark and kept[-1:].strip()):
            kept += sign
    return kept


def _explain_environment(name: str) -> str:
    if name.removesuffix("*") in amsmath.ENVIRONMENTS:
        return f"this \\begin{{{name}}} has no \\end{{{name}}}"
    close = errors.closest(name, amsmath.ENVIRONMENTS)
    hint = f"Did you mean '{close}'?" if close else "Put it between two $$"
    return f"\\begin{{{name}}} can't start a formula. {hint}"


def _find_notes(state: state_core.StateCore) -> None:
    """Turns quotes that start with `[!NOTE]` into notes."""
    found = state.tokens
    index = 0
    while index < len(found) - 2:
        start, paragraph, inline = found[index : index + 3]
        index += 1
        if start.type != "blockquote_open" or inline.type != "inline":
            continue
        first, _, rest = inline.content.partition("\n")
        match = _NOTE.fullmatch(first.strip())
        if not match:
            continue
        end = next(
            token
            for token in found[index:]
            if token.type == "blockquote_close" and token.level == start.level
        )
        start.type, end.type = "note_open", "note_close"
        start.info = match[1].lower()
        start.content = match[2] or start.info
        if rest:
            inline.content = rest
            if inline.map:
                inline.map = [inline.map[0] + 1, inline.map[1]]
        else:
            # The line with the kind of note was a paragraph of its own.
            position = found.index(paragraph)
            del found[position : position + 3]
