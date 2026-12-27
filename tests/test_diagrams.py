"""Tests for drawings made of text."""

import re
import textwrap

import pytest

from mymi import errors
from mymi.render import diagrams
from mymi.render import fences

KINDS = {
    "flowchart": "flowchart LR\n a[one] -->|x| b{two}",
    "sequence": "sequenceDiagram\n you->>bot: /ping\n bot-->>you: Pong!",
    "state": "stateDiagram-v2\n [*] --> idle\n idle --> busy: work",
    "class": "classDiagram\n class Bot {\n +run()\n }\n Bot <|-- Ping",
    "entities": "erDiagram\n USER ||--o{ POST : writes",
    "gantt": "gantt\n section A\n first :a1, 2026-01-01, 10d",
    "pie": 'pie\n "Dogs" : 386\n "Cats" : 85',
    "git": "gitGraph\n commit\n branch dev\n commit",
    "timeline": "timeline\n 2002 : one\n 2004 : two : three",
    "mindmap": "mindmap\n root((mymi))\n  posts\n  themes",
    "journey": "journey\n section Work\n  Make tea: 5: Me",
    "quadrant": "quadrantChart\n x-axis Low --> High\n A: [0.3, 0.6]",
    "chart": "xychart-beta\n x-axis [jan, feb]\n bar [20, 50]",
    "kanban": "kanban\n todo[To do]\n  t1[write docs]",
    "block": 'block-beta\n columns 2\n a["one"] b["two"]',
    "packet": 'packet-beta\n 0-15: "Source"\n 16-31: "Goal"',
    "treemap": 'treemap-beta\n "A"\n  "a1": 10\n  "a2": 20',
    "architecture": (
        "architecture-beta\n service db(database)[Data]\n"
        " service app(server)[App]\n db:L -- R:app"
    ),
}


def draw(first_line: str, *lines: str) -> str:
    fence = fences.parse(first_line, "\n".join(lines) + "\n")
    return diagrams.KINDS[fence.language](fence).html


def fail(first_line: str, *lines: str) -> str:
    with pytest.raises(errors.MistakeError) as caught:
        draw(first_line, *lines)
    return f"{caught.value.line}: {caught.value}"


def measure(html: str, name: str = "") -> int:
    """Returns the columns of a picture, and checks that it fits in."""
    match = re.search(
        rf'<pre[^>]*"{name}[^>]*--columns: (\d+)">(.*?)</pre>', html, re.DOTALL
    )
    assert match
    lines = re.sub(r"<[^>]*>|&[a-z#0-9]+;", "", match[2]).splitlines()
    assert max(map(len, lines)) <= int(match[1])
    return int(match[1])


@pytest.mark.parametrize("name", KINDS)
def test_every_kind_of_diagram_is_drawn(name: str) -> None:
    html = draw("mermaid", KINDS[name])
    assert measure(html) > 5
    assert "<details>" in html
    assert "<script" not in html


def test_diagrams_have_two_widths() -> None:
    names = [f"n{number}[a longer name {number}]" for number in range(4)]
    html = draw("mermaid alt=\"four 'n' more\"", "graph LR", "-->".join(names))
    assert 44 < measure(html, "wide") <= 90
    assert measure(html, "narrow") <= 44
    assert html.count('aria-label="four &#x27;n&#x27; more"') == 2


def test_a_small_diagram_is_drawn_once() -> None:
    html = draw("mermaid", "graph LR", "a --> b")
    assert html.count('role="img"') == 1
    assert "narrow" not in html


def test_the_source_of_a_diagram_is_there_and_escaped() -> None:
    html = draw("mermaid", "graph LR", "a[&lt;b&gt;] --> b[<i>x</i>]")
    assert "a[&amp;lt;b&amp;gt;] --&gt; b[&lt;i&gt;x&lt;/i&gt;]" in html
    assert "<i>" not in html


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        (["", "sankey-beta", "a,b,3"], "2: mymi can't draw sankey diagrams"),
        (["C4Context"], "1: mymi can't draw C4 diagrams"),
        (
            ["flowchrt LR", "a --> b"],
            (
                "1: Unknown diagram type 'flowchrt'. Start the diagram with "
                "its type, such as flowchart TD, sequenceDiagram or "
                "classDiagram"
            ),
        ),
        ([], "0: there is nothing in this diagram"),
        (["mindmap"], "0: there is nothing in this diagram"),
        (["graph LR", "a --> b[x", "b --> c"], "2: this [ is never closed"),
        (["graph LR", "a[(db] --> b"], "2: there is no [ for this ]"),
        (["graph LR", "a --> b]"], "2: there is no [ for this ]"),
        (["graph LR", 'a["x] --> b'], '2: this " is never closed'),
        (
            ["graph LR", "a --> b", "a -> b"],
            "3: this line of the diagram can't be read: a -> b",
        ),
        (
            ["sequenceDiagram", "a->>b: hi", "a->>b hi"],
            "3: this diagram has a mistake: Unrecognized line: 'a->>b hi'",
        ),
    ],
)
def test_a_diagram_that_can_not_be_drawn_is_refused(
    lines: list[str], message: str
) -> None:
    assert fail("mermaid", *lines) == message


@pytest.mark.parametrize(
    "line",
    [
        "a>flag] --> b",
        "a[x y>z] --> b",
        'a["x [y"] --> b',
        'a["two\nlines"] --> b',
        "a -->|x (y| b",
        "a[/x/] --> b[\\y\\]",
        "a([x]) --> b[[y]]",
        "a((x)) --> b{{y}}",
        'a@{\n shape: rect,\n label: "x"\n} --> b',
        "%% a [comment\na --> b",
        "a --> b\nstyle a fill:#fff\nclassDef x fill:#000\nclass a x",
    ],
)
def test_everything_flowcharts_allow_is_fine(line: str) -> None:
    assert measure(draw("mermaid", "%% hi", "graph LR", line)) > 5


def test_colours_inside_a_diagram_are_no_mistake() -> None:
    lines = ["classDiagram", "class Bot", "style Bot fill:#f00"]
    assert "Bot" in draw("mermaid", *lines)


def test_no_word_is_cut_for_phones() -> None:
    html = draw(
        "mermaid",
        "sequenceDiagram",
        "consumer->>condition: wait()",
        'producer->>producer: append("x")',
        "producer->>condition: notify()",
    )
    assert measure(html, "narrow") < measure(html, "wide")
    narrow = html.partition('<pre class="narrow"')[2].partition("</pre>")[0]
    for word in ("consumer", "condition", "producer", "append(", "notify()"):
        assert word in narrow


def test_a_picture_marks_the_part_that_matters() -> None:
    html = draw('ascii alt="A cat"', r" /\_/\ ", "( [[o.o]] )", " > ^ <")
    assert " /\\_/\\\n( <mark>o.o</mark> )\n" in html
    assert ' &gt; <span class="arrow">^</span> &lt;</pre>' in html
    assert 'aria-label="A cat"' in html
    assert measure(html) == 7


@pytest.mark.parametrize(
    ("line", "shown"),
    [
        ("[[[x]]]", "<mark>[x]</mark>"),
        ("[[a]] [ ] [[c]]", "<mark>a</mark> [ ] <mark>c</mark>"),
        ("[[<b>]]", "<mark>&lt;b&gt;</mark>"),
        ("\t|", "    |"),
    ],
)
def test_marks_are_read_exactly(line: str, shown: str) -> None:
    assert f">{shown}</pre>" in draw("ascii", line)


@pytest.mark.parametrize(
    ("line", "shown"),
    [
        (
            "| get lock 12 |",
            (
                '| <span class="box">get lock</span>'
                ' <span class="number">12</span> |'
            ),
        ),
        ("4.7", '<span class="number">4.7</span>'),
        # These stay in one piece, or the font can't join them.
        ("+----+ <---->", "+----+ &lt;----&gt;"),
        (
            "| v ^",
            '| <span class="arrow">v</span> <span class="arrow">^</span>',
        ),
        ("vs", '<span class="box">vs</span>'),
        ("|__my_name2__|", '|__<span class="box">my_name2</span>__|'),
        ("a&b", '<span class="box">a</span>&amp;<span class="box">b</span>'),
        # What matters has the colour of the mark only.
        ("[[try 1]]", "<mark>try 1</mark>"),
    ],
)
def test_words_and_numbers_have_colours_but_lines_have_none(
    line: str, shown: str
) -> None:
    assert f">{shown}</pre>" in draw("ascii", line)


def test_wide_letters_count_twice() -> None:
    assert measure(draw("ascii", "日本")) == 4


FRAMES = textwrap.dedent("""\
    [[a]]..
    > one
    ---
    .[[<]].wide
    > two & <b>
    > more
    """)


def test_an_animation_shows_its_last_frame_first() -> None:
    html = draw('frames fps=3 play="send <x>"', FRAMES)
    first, last = re.findall("<pre.*?</pre>", html, re.DOTALL)
    assert first == '<pre data-caption="one" hidden><mark>a</mark>..</pre>'
    assert last == (
        '<pre data-caption="two &amp; &lt;b&gt; more">'
        '.<mark>&lt;</mark>.<span class="box">wide</span></pre>'
    )
    assert "--columns: 7" in html
    assert 'data-fps="3"' in html
    assert ">two &amp; &lt;b&gt; more</p></div>\n</figcaption>" in html
    # Its space stays free, so that the page doesn't jump.
    assert '<div data-longest="two &amp; &lt;b&gt; more">' in html
    assert "hidden>send &lt;x&gt;</button>" in html


def test_an_animation_can_go_step_by_step() -> None:
    html = draw("frames step", FRAMES)
    assert "data-step" in html
    assert "data-fps" not in html
    assert ">next step</button>" in html


@pytest.mark.parametrize(
    ("kind", "text"),
    [("ascii", "x"), ("frames", FRAMES), ("mermaid", "graph LR\na --> b")],
)
def test_a_drawing_has_a_caption_if_it_is_asked_for(
    kind: str, text: str
) -> None:
    caption = '<p class="caption">Fig 1. &lt;b&gt;</p>\n'
    fence = fences.parse(f'{kind} caption="Fig 1. <b>"', text)
    drawing = diagrams.KINDS[kind](fence)
    assert f"{caption}</figcaption>" in drawing.html
    assert drawing.feed.endswith(caption)
    assert 'class="caption"' not in draw(kind, text)


def test_feed_readers_get_the_last_frame() -> None:
    fence = fences.parse("frames", FRAMES)
    assert diagrams.draw_frames(fence).feed == (
        "<pre>.&lt;.wide</pre>\n<p>two &amp; &lt;b&gt; more</p>\n"
    )


@pytest.mark.parametrize(
    ("first_line", "lines", "message"),
    [
        ("ascii", [], "0: there is nothing in this drawing"),
        ("ascii", ["ok", "[[x"], "2: there is no ]] for this [["),
        ("ascii", ["x]] [[y]]"], "1: there is no [[ for this ]]"),
        ("frames", ["a", "---", "---", "b"], "3: this frame is empty"),
        ("frames", ["> only words"], "1: this frame is empty"),
        ("frames", ["a", "---", "b", "[[c"], "4: there is no ]] for this [["),
        (
            "frames fps=60",
            ["a"],
            "0: 'fps' has to be a number from 1 to 10, not '60'",
        ),
        (
            "frames step fps=3",
            ["a"],
            "0: with 'step', the reader sets the pace. Remove 'fps'",
        ),
        (
            "frames stepp",
            ["a"],
            "0: there is no option called 'stepp'. Did you mean 'step'?",
        ),
    ],
)
def test_mistakes_in_drawings_are_explained(
    first_line: str, lines: list[str], message: str
) -> None:
    assert fail(first_line, *lines) == message


@pytest.mark.parametrize(
    ("kind", "line"),
    [
        ("state", " busy -> idle"),
        ("gantt", " second a2, after a1, 5d"),
        ("journey", "  Drink tea 3 Me"),
        ("chart", " lin [30, 40]"),
        ("packet", ' 32-47 "Rest"'),
        ("treemap", "  a3: 20"),
        ("architecture", " db:L -> R:app"),
    ],
)
def test_no_line_of_a_diagram_is_lost(kind: str, line: str) -> None:
    lines = KINDS[kind].split("\n")
    where = len(lines) + 1
    assert fail("mermaid", *lines, line) == (
        f"{where}: this line of the diagram can't be read: {line.strip()}"
    )


@pytest.mark.parametrize(
    ("kind", "lines"),
    [
        ("state", " direction LR\n idle\n idle --> busy: work\n %% hi"),
        ("state", " state busy {\n  a --> b\n }\n note right of idle: hi"),
        ("state", " classDef x fill:#f00\n class idle x"),
        ("gantt", " title x\n dateFormat YYYY-MM-DD\n axisFormat %d\n"),
        ("gantt", " todayMarker off\n excludes weekends\n b :2026-02-01, 1d"),
        ("chart", ' title "x"\n y-axis 0 --> 50\n line [20, 50]'),
        ("journey", " title x\n section Home\n  Sleep: 3: Me, You"),
        ("treemap", ' "B": 5\n\n'),
    ],
)
def test_lines_that_change_little_are_fine(kind: str, lines: str) -> None:
    assert measure(draw("mermaid", KINDS[kind], lines)) > 5


def test_a_diagram_with_a_title_is_checked_too() -> None:
    title = ["---", "title: my [flow", "---"]
    assert measure(draw("mermaid", *title, "graph LR", "a --> b")) > 5
    message = fail("mermaid", *title, "graph LR", "a[x --> b")
    assert message == "5: this [ is never closed"
    message = fail("mermaid", "  %% hi", "graph LR", "a[x --> b")
    assert message == "3: this [ is never closed"


@pytest.mark.parametrize(
    "line", ["b -->", "--> b", "b -->|x|", "b ==>", "b -.->", "b ---"]
)
def test_an_arrow_needs_two_ends(line: str) -> None:
    assert fail("mermaid", "graph LR", "a --> b", line) == (
        f"3: this arrow needs something on both sides: {line}"
    )


def test_a_day_has_to_exist() -> None:
    lines = ["gantt", " first :a1, 2026-13-01, 10d"]
    assert fail("mermaid", *lines) == "2: there is no day 2026-13-01"
