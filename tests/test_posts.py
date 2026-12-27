"""Tests for reading posts and finding mistakes in them."""

import dataclasses
import datetime as dt
import pathlib
import re
import textwrap
import time

import pytest

from mymi import errors
from mymi import models
from mymi.blog import posts
from mymi.blog import search
from mymi.blog import settings
from mymi.render import colours
from mymi.render import diagrams
from mymi.render import latex
from mymi.render import markdown
from mymi.web import site

NOW = dt.datetime(2026, 12, 26, 12, tzinfo=dt.UTC)
HEADER = "---\ntitle: a\ndate: 2026-12-25\n---\n"


def read(root: pathlib.Path, *, raw_html: bool = False) -> posts.Library:
    config = settings.Settings(
        url="https://example.com", redirects={"/old": "https://example.com"}
    )
    with latex.Latex() as formulas:
        parser = markdown.Markdown(
            raw_html=raw_html,
            code=colours.draw,
            drawings=diagrams.KINDS,
            formula=formulas.draw,
        )
        return posts.read(root, config, render=parser.read, now=NOW)


def read_one(
    root: pathlib.Path, text: str, *, raw_html: bool = False
) -> models.Post:
    """Reads one post without mistakes."""
    write(root, "a.md", text)
    library = read(root, raw_html=raw_html)
    assert library.problems == ()
    return library.visible(NOW)[0]


def write(root: pathlib.Path, name: str, text: str) -> None:
    path = root / "posts" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, "utf-8")


def problems(root: pathlib.Path) -> list[str]:
    return [str(problem) for problem in read(root).problems]


def test_a_post_has_all_its_settings(tmp_path: pathlib.Path) -> None:
    post = read_one(
        tmp_path,
        textwrap.dedent("""\
            ---
            title: "notes: 2026"
            date: 2026-12-25 16:00
            updated: 2026-12-26T09:00:00+01:00
            summary: >
              one line
              in two
            tags: [phobos, python, phobos]
            slug: /ping
            author: arty
            art: ping pong
            card: mustard
            toc: false
            ---
            Hello.
            """),
    )
    paris = dt.timezone(dt.timedelta(hours=1))
    assert post.header == models.Header(
        title="notes: 2026",
        date=dt.datetime(2026, 12, 25, 16, tzinfo=dt.UTC),
        updated=dt.datetime(2026, 12, 26, 9, tzinfo=paris),
        summary="one line in two",
        tags=("phobos", "python"),
        slug="ping",
        author="arty",
        art="ping pong",
        card="mustard",
        toc=False,
    )
    assert post.address == "/ping"
    assert post.source == "Hello.\n"


def test_numbers_and_words_can_be_a_title(tmp_path: pathlib.Path) -> None:
    text = "---\ntitle: 1984\ndate: 2026-12-25\ntags: a, b\n---\n"
    header = read_one(tmp_path, text).header
    assert header.title == "1984"
    assert header.tags == ("a", "b")


def test_the_settings_of_deno_blog_posts_still_work(
    tmp_path: pathlib.Path,
) -> None:
    header = read_one(
        tmp_path,
        "---\ntitle: a\npublish_date: 2026-12-25\nsnippet: b\n"
        "pathname: /c\n---\n",
    ).header
    assert header.date == dt.datetime(2026, 12, 25, tzinfo=dt.UTC)
    assert header.summary == "b"
    assert header.slug == "c"
    text = "---\ntitle: a\ndate: 2026-12-25\ndescription: d\n---\n"
    assert read_one(tmp_path, text).summary == "d"


def test_a_missing_summary_is_taken_from_the_text(
    tmp_path: pathlib.Path,
) -> None:
    body = "## not this\n\nThis *one*.\n\n" + "word " * 100
    summary = read_one(tmp_path, HEADER + body).summary
    assert summary.startswith("This one. word word")
    assert summary.endswith("word…")
    assert len(summary) <= 160


def test_the_time_to_read_is_at_least_a_minute(
    tmp_path: pathlib.Path,
) -> None:
    assert read_one(tmp_path, HEADER + "word").document.minutes == 1
    long = HEADER + "word " * 900
    assert read_one(tmp_path, long).document.minutes == 4


def test_folders_and_windows_files_work(tmp_path: pathlib.Path) -> None:
    text = "\ufeff" + HEADER.replace("\n", "\r\n") + "[b](../b.md)\r\n"
    write(tmp_path, "2026/a.md", "")
    (tmp_path / "posts/2026/a.md").write_bytes(text.encode())
    write(tmp_path, "b.md", HEADER + "[a](a.md)")
    write(tmp_path, ".trash/c.md", "")
    library = read(tmp_path)
    assert library.problems == ()
    found = {post.address: post for post in library.visible(NOW)}
    assert set(found) == {"/a", "/b"}
    assert '<a href="/a">' in found["/b"].document.html


def test_the_newest_post_comes_first(tmp_path: pathlib.Path) -> None:
    for name, day in (("a", 1), ("b", 3), ("c", 2), ("d", 3)):
        text = f"---\ntitle: {name}\ndate: 2026-12-0{day}\n---\n"
        write(tmp_path, f"{name}.md", text)
    order = [post.header.title for post in read(tmp_path).visible(NOW)]
    assert order == ["b", "d", "c", "a"]


@pytest.mark.parametrize(
    ("header", "message"),
    [
        (
            "taggs: x",
            (
                "2: error: there is no setting called 'taggs'. "
                "Did you mean 'tags'?"
            ),
        ),
        ("title: ''", "2: error: 'title' is empty"),
        ("title: [a]", "2: error: 'title' has to be one line of text"),
        (
            "date: tomorrow",
            (
                "2: error: 'date' has to look like 2026-12-26 or "
                "2026-12-26 16:00, not 'tomorrow'"
            ),
        ),
        ("draft: maybe", "2: error: 'draft' has to be true or false"),
        (
            "card: mustrad",
            (
                "2: error: there is no card called 'mustrad'. "
                "Did you mean 'mustard'?"
            ),
        ),
        ("tags: [a/b]", "2: error: a topic can't have a '/': a/b"),
        (
            "slug: my post",
            (
                "2: error: 'my post' can't be an address. Choose another "
                "'slug' with only letters, digits, - and _"
            ),
        ),
        (
            "slug: tags",
            (
                "2: error: the blog needs the address /tags itself. "
                "Choose another 'slug'"
            ),
        ),
    ],
)
def test_wrong_settings_of_a_post_are_explained(
    tmp_path: pathlib.Path, header: str, message: str
) -> None:
    rest = {"title": "title: a", "date": "date: 2026-12-25"}
    rest.pop(header.split(":", maxsplit=1)[0], None)
    lines = "\n".join([header, *rest.values()])
    write(tmp_path, "a.md", f"---\n{lines}\n---\n")
    assert problems(tmp_path) == [f"posts/a.md:{message}"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "hello",
            (
                "1: error: the file has to start with its settings, between "
                "two lines that say ---"
            ),
        ),
        (
            "---\ntitle: a\n",
            (
                "1: error: the file has to start with its settings, between "
                "two lines that say ---"
            ),
        ),
        (
            "---\ndate: 2026-12-25\ntitle: a: b\n---\n",
            (
                "3: error: this can't be read: text with a colon in it needs "
                '"quotes"'
            ),
        ),
        (
            "---\ntitle: a\n---\n",
            "1: error: 'date' is missing. Add a line such as date: 2026-12-26",
        ),
        (
            "---\ntitle: a\ntitle: b\ndate: 2026-12-25\n---\n",
            "3: error: 'title' is there twice. Remove one",
        ),
    ],
)
def test_a_broken_header_is_explained(
    tmp_path: pathlib.Path, text: str, message: str
) -> None:
    write(tmp_path, "a.md", text)
    assert problems(tmp_path) == [f"posts/a.md:{message}"]


def test_two_posts_can_not_share_an_address(tmp_path: pathlib.Path) -> None:
    write(tmp_path, "a.md", HEADER)
    write(tmp_path, "sub/a.md", HEADER)
    assert problems(tmp_path) == [
        (
            "posts/sub/a.md:1: error: posts/a.md has the address /a too. "
            "Set another 'slug' in one of them"
        )
    ]


def test_a_file_name_can_be_a_wrong_address(tmp_path: pathlib.Path) -> None:
    write(tmp_path, "feed.md", HEADER)
    write(tmp_path, "my post.md", HEADER)
    assert problems(tmp_path) == [
        (
            "posts/feed.md:1: error: the blog needs the address /feed itself. "
            "Set a 'slug'"
        ),
        (
            "posts/my post.md:1: error: 'my post' can't be an address. "
            "Set a 'slug' with only letters, digits, - and _"
        ),
    ]


def test_every_mistake_is_reported_at_once(tmp_path: pathlib.Path) -> None:
    (tmp_path / "static").mkdir()
    (tmp_path / "static/scarf.jpg").touch()
    write(
        tmp_path,
        "a.md",
        HEADER
        + textwrap.dedent("""\
            Two lines, and the
            second has [a link](/pnig).

            - ![x](scraf.jpg)
            - ![y](http://example.com/y.jpg)
            - [b](ping.md#the-trap)

            ```pyton
            x
            ```

            ```python titel="x"
            y
            ```

            ```
            never closed
            """),
    )
    write(tmp_path, "ping.md", HEADER + "## the trip\n[no](#nope)")
    assert problems(tmp_path) == [
        (
            "posts/a.md:6: error: this link goes nowhere: /pnig. "
            "Did you mean '/ping'?"
        ),
        (
            "posts/a.md:8: error: there is no picture scraf.jpg in static/. "
            "Did you mean 'scarf.jpg'?"
        ),
        (
            "posts/a.md:9: error: pictures from other sites need https, or "
            "browsers don't show them: http://example.com/y.jpg"
        ),
        (
            "posts/a.md:10: error: posts/ping.md has no part #the-trap. "
            "Did you mean '#the-trip'?"
        ),
        (
            "posts/a.md:12: warning: there is no language called 'pyton'. "
            "Did you mean 'python'?"
        ),
        (
            "posts/a.md:16: error: there is no option called 'titel'. "
            "Did you mean 'title'?"
        ),
        (
            "posts/a.md:20: error: this code block has no end. "
            "Add a line with ``` below it"
        ),
        "posts/ping.md:6: error: posts/ping.md has no part #nope",
    ]


def test_links_to_hidden_posts_are_reported(tmp_path: pathlib.Path) -> None:
    write(tmp_path, "a.md", HEADER + "[d](draft.md)\n[l](later.md)")
    write(
        tmp_path, "draft.md", HEADER.replace("---\n", "---\ndraft: true\n", 1)
    )
    write(tmp_path, "later.md", HEADER.replace("-25", "-27"))
    assert problems(tmp_path) == [
        "posts/a.md:5: error: this link goes to a draft: posts/draft.md",
        (
            "posts/a.md:6: warning: this link goes nowhere until "
            "posts/later.md appears on 2026-12-27"
        ),
    ]


@pytest.mark.parametrize(
    ("target", "address"),
    [
        ("b.md", "/bee"),
        ("b.md#the-end", "/bee#the-end"),
        ("/bee", "/bee"),
        ("bee", "/bee"),
        ("/bee.md", "/bee.md"),
        ("/", "/"),
        ("/old", "/old"),
        ("/tags/x%20y", "/tags/x%20y"),
        ("/feed.xml", "/feed.xml"),
        ("/search?q=a", "/search?q=a"),
        ("my%20file.pdf", "/files/my%20file.pdf"),
        ("/files/my%20file.pdf", "/files/my%20file.pdf"),
        ("https://example.com/a?b=c&d#e", "https://example.com/a?b=c&amp;d#e"),
        ("mailto:me@example.com", "mailto:me@example.com"),
    ],
)
def test_links_point_to_the_right_address(
    tmp_path: pathlib.Path, target: str, address: str
) -> None:
    (tmp_path / "static").mkdir()
    (tmp_path / "static/my file.pdf").touch()
    write(
        tmp_path,
        "b.md",
        "---\ntitle: b\ndate: 2026-12-01\nslug: bee\ntags: [x y]\n---\n"
        "## the end",
    )
    post = read_one(tmp_path, f"{HEADER}[x]({target})")
    assert f'<a href="{address}">x</a>' in post.document.html


PARTS = """
## one & *two*

### a smaller one

## <b>

> ## in a quote

- ## in a list

## one & two
"""


def test_parts_lead_to_the_parts_next_to_them(tmp_path: pathlib.Path) -> None:
    html = read_one(tmp_path, HEADER + PARTS).document.html
    parts = re.findall(r'<header class="part">.*?</header>', html, re.DOTALL)
    assert len(parts) == 3
    first, second, third = parts
    assert '<p class="place">1/3</p>\n<h2 id="one-two">one &amp;' in first
    assert (
        '<p class="switch"><a class="next" href="#b"'
        ' aria-label="next part: &lt;b&gt;">&lt;b&gt;</a></p>'
    ) in first
    assert first.count("<a") == 2, "one of them is the link to the part"
    assert '<p class="place">2/3</p>\n<h2 id="b">&lt;b&gt;' in second
    assert (
        '<p class="switch"><a href="#one-two"'
        ' aria-label="previous part: one &amp; two">one &amp; two</a>'
        '<a class="next" href="#one-two-2"'
        ' aria-label="next part: one &amp; two">one &amp; two</a></p>'
    ) in second
    assert '<p class="place">3/3</p>\n<h2 id="one-two-2">' in third
    assert 'aria-label="previous part: &lt;b&gt;">&lt;b&gt;</a></p>' in third


def test_smaller_and_inner_headings_are_no_parts(
    tmp_path: pathlib.Path,
) -> None:
    html = read_one(tmp_path, HEADER + PARTS).document.html
    rest = re.sub(
        r'<header class="part">.*?</header>', "", html, flags=re.DOTALL
    )
    for start in ('<h3 id="a-smaller-one">', '<h2 id="in-a-quote">'):
        assert start in rest
    assert '<h2 id="in-a-list">' in rest


@pytest.mark.parametrize("text", ["## one", "## one\n\n> ## two", "### one"])
def test_a_single_part_has_no_way_to_others(
    tmp_path: pathlib.Path, text: str
) -> None:
    html = read_one(tmp_path, HEADER + text).document.html
    assert 'id="one"' in html
    assert "<header" not in html
    assert 'class="switch"' not in html


def test_feed_readers_get_plain_headings(tmp_path: pathlib.Path) -> None:
    feed = read_one(tmp_path, HEADER + PARTS).document.feed
    assert "&lt;b&gt;</h2>" in feed
    for part in ("<header", "1/3", "switch", "anchor"):
        assert part not in feed


def test_code_has_a_caption_if_it_is_asked_for(tmp_path: pathlib.Path) -> None:
    code = '```python title="a.py" caption="Fig 1. <b>"\nx = 1\n```'
    document = read_one(tmp_path, HEADER + code).document
    caption = '<p class="caption">Fig 1. &lt;b&gt;</p>'
    assert f"</pre>\n{caption}\n</figure>" in document.html
    assert f"</pre>\n{caption}" in document.feed
    plain = read_one(tmp_path, f"{HEADER}```python\nx = 1\n```").document
    assert "caption" not in plain.html.replace("figcaption", "")


def test_feed_readers_get_full_addresses(tmp_path: pathlib.Path) -> None:
    (tmp_path / "static").mkdir()
    (tmp_path / "static/x.jpg").touch()
    body = "## b\n\n[x](#b) [y](/a) ![z](x.jpg)\n\n```python\nif x:\n```"
    feed = read_one(tmp_path, HEADER + body).document.feed
    assert 'href="https://example.com/a#b"' in feed
    assert 'href="https://example.com/a"' in feed
    assert 'src="https://example.com/files/x.jpg"' in feed
    assert "<pre><code>if x:" in feed
    assert "button" not in feed


def test_pictures_outside_static_are_refused(tmp_path: pathlib.Path) -> None:
    (tmp_path / "static").mkdir()
    write(tmp_path, "a.md", HEADER + "![x](../posts/a.md)")
    assert problems(tmp_path) == [
        "posts/a.md:5: error: there is no picture ../posts/a.md in static/"
    ]


def test_html_in_a_post_is_escaped_unless_it_is_allowed(
    tmp_path: pathlib.Path,
) -> None:
    text = HEADER + "a <b>b</b>\n\n<script>alert(1)</script>"
    escaped = read_one(tmp_path, text).document.html
    assert "<b>" not in escaped
    assert "&lt;script&gt;" in escaped
    allowed = read_one(tmp_path, text, raw_html=True).document.html
    assert "<b>b</b>" in allowed


def test_dangerous_links_stay_text(tmp_path: pathlib.Path) -> None:
    text = HEADER + "[x](javascript:alert(1))"
    assert "<a" not in read_one(tmp_path, text).document.html


def test_everything_in_markdown_works(tmp_path: pathlib.Path) -> None:
    document = read_one(
        tmp_path,
        HEADER
        + textwrap.dedent("""\
            ## one, *two*

            ## one two

            ### three

            ~~gone~~ and a note.[^1]

            [^1]: At the end.

            - [x] done
            - [ ] not yet

            term
            : what it means

            a | b
            --|--
            1 | 2

            > a quote

            > [!NOTE]
            > Good to know.

            > [!caution] read <this> first
            >
            > Careful.

            ```python title="<bot>.py"
            print("hi")
            ```
            """),
    ).document
    assert [(part.level, part.id) for part in document.headings] == [
        (2, "one-two"),
        (2, "one-two-2"),
        (3, "three"),
    ]
    for part in (
        "<s>gone</s>",
        'href="#fn1"',
        "At the end.",
        'type="checkbox"',
        "<dt>term</dt>",
        "<td>2</td>",
        "<blockquote>\n<p>a quote",
        '<p class="note-title">note</p>\n<p>Good to know.</p>',
        '<p class="note-title">read &lt;this&gt; first</p>\n<p>Careful.</p>',
        "&lt;bot&gt;.py",
        '<span class="nb">print</span>',
    ):
        assert part in document.html
    assert 'print("hi")' in document.text


def test_no_line_starts_with_the_comma_after_a_formula(
    tmp_path: pathlib.Path,
) -> None:
    text = "With $a$, or $b$ c, ($d$)."
    document = read_one(tmp_path, HEADER + text).document
    assert document.html.count('<span class="with-signs">') == 2
    assert "</span>,</span> or <span" in document.html
    assert "</span> c, (<span" in document.html
    assert "</span>).</span></p>" in document.html
    assert "with-signs" not in document.feed
    assert document.text == "With a, or b c, (d)."


def test_formulas_are_typeset_on_the_server(tmp_path: pathlib.Path) -> None:
    body = textwrap.dedent("""\
        Inline $e^{i\\pi} + 1 = 0$, and $$x$$ too.

        $$
        \\int_0^1 x\\,dx
        $$

        \\begin{align}
        a &= b \\\\
        c &= d
        \\end{align}

        \\begin{align*}
        a &= b
        \\end{align*}
        """)
    document = read_one(tmp_path, HEADER + body).document
    assert document.formulas
    assert document.html.count('class="katex"') == 5
    assert document.html.count('class="katex-display"') == 4
    assert "$" not in document.html


@pytest.mark.parametrize("name", ["align", "gather", "equation"])
def test_formulas_have_numbers_unless_they_have_a_star(
    tmp_path: pathlib.Path, name: str
) -> None:
    body = f"\\begin{{{name}}}\na\n\\end{{{name}}}"
    numbered = read_one(tmp_path, HEADER + body).document.html
    starred = read_one(tmp_path, HEADER + body.replace("}", "*}")).document
    assert "eqn-num" in numbered
    assert "eqn-num" not in starred.html


def test_prices_are_not_formulas(tmp_path: pathlib.Path) -> None:
    text = "It costs $5 or $10, not $ 6 and not US$7."
    document = read_one(tmp_path, HEADER + text).document
    assert document.html == f"<p>{text}</p>\n"
    assert not document.formulas


def test_a_broken_formula_is_reported_with_its_line(
    tmp_path: pathlib.Path,
) -> None:
    body = "One\ntwo $\\frac{1}{$\n\n$$\na\n\\foo\n$$\n\n- $\\bar$"
    write(tmp_path, "a.md", HEADER + body)
    assert problems(tmp_path) == [
        (
            "posts/a.md:6: error: this formula has a mistake: Unexpected end "
            "of input in a macro argument, expected '}'"
        ),
        (
            "posts/a.md:10: error: this formula has a mistake: Undefined "
            "control sequence: \\foo"
        ),
        (
            "posts/a.md:13: error: this formula has a mistake: Unexpected end "
            "of input in a macro argument, expected '}'"
        ),
    ]
    html = read(tmp_path).visible(NOW)[0].document.html
    assert '<span class="mistake"><code>\\frac{1}{</code></span>' in html


def test_feed_readers_get_formulas_without_styles(
    tmp_path: pathlib.Path,
) -> None:
    feed = read_one(tmp_path, HEADER + "$x^2$").document.feed
    assert "<math" in feed
    assert "katex-html" not in feed
    assert "style=" not in feed


def test_a_diagram_with_a_mistake_shows_its_source(
    tmp_path: pathlib.Path,
) -> None:
    body = "One.\n\n```mermaid\ngraph LR\n  a[x --> b\n```"
    write(tmp_path, "a.md", HEADER + body)
    assert problems(tmp_path) == [
        "posts/a.md:9: error: this [ is never closed"
    ]
    post = read(tmp_path).visible(NOW)[0]
    assert '<div class="mistake">' in post.document.html
    assert "a[x --&gt; b" in post.document.html


def test_the_example_blog_has_no_mistakes() -> None:
    root = pathlib.Path(__file__).parents[1] / "example"
    assert site.read(root, {}).library.problems == ()


@pytest.mark.parametrize("sign", ["\x0b", "\x0c", "\x85", "\u2028"])
def test_only_real_line_breaks_are_counted(
    blog: pathlib.Path, sign: str
) -> None:
    text = f"a{sign}b\n\n```frames\na{sign}b\n```\n\n[x](/no)\n"
    (blog / "posts/pasted.md").write_text(
        f"---\ntitle: x\ndate: 2026-12-26\n---\n{text}", "utf-8"
    )
    (problem,) = site.read(blog, {}).library.problems
    assert (problem.line, problem.text[:14]) == (11, "this link goes")


@pytest.mark.parametrize(
    "address",
    [
        "https://example.com/?q=c%23+x",
        "https://example.com/a%2Fb%25",
        "https://example.com/?next=https%3A%2F%2Fx.org%2F%3Fa%3D1%26b%3D2",
        "https://example.com/caf%E9",
        "mailto:me@example.com?subject=a%26b",
        "/tags/c%23",
        "/files/c%231.png",
        "#top",
        "/a.md",
        "/a?x=1#top",
    ],
)
def test_addresses_stay_as_they_were_written(
    tmp_path: pathlib.Path, address: str
) -> None:
    (tmp_path / "static").mkdir()
    (tmp_path / "static/c#1.png").touch()
    header = HEADER.replace("---\n", '---\ntags: ["c#"]\n', 1)
    post = read_one(tmp_path, f"{header}[x]({address})")
    assert f'href="{address}"' in post.document.html.replace("&amp;", "&")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "one\n[x](https://[your-server)",
            "6: error: this address can't be read: https://[your-server",
        ),
        (
            "![x](https://a.com[1])",
            "5: error: this address can't be read: https://a.com[1]",
        ),
        (
            "[x](javascript%3Aalert(1))",
            "5: error: this link goes nowhere: javascript:alert(1)",
        ),
        ("[a](/no)\n[b](/no)", "5: error: this link goes nowhere: /no"),
        ("[a](/no)\n[b](/no)", "6: error: this link goes nowhere: /no"),
        ("[x](/b.md)", "5: error: this link goes to a draft: posts/b.md"),
        ("[x](/og/b.png)", "5: error: this link goes to a draft: posts/b.md"),
        ("[x](#fnord)", "5: error: posts/a.md has no part #fnord"),
    ],
)
def test_links_that_can_not_work_are_reported(
    tmp_path: pathlib.Path, text: str, message: str
) -> None:
    write(tmp_path, "a.md", HEADER + text)
    write(
        tmp_path, "b.md", HEADER.replace("title: a", "title: b\ndraft: true")
    )
    assert f"posts/a.md:{message}" in problems(tmp_path)


def test_html_can_have_parts_to_link_to(tmp_path: pathlib.Path) -> None:
    text = '<h2 id="one">x</h2>\n\n<b name=two>x</b> [a](#one) [b](#two)'
    read_one(tmp_path, HEADER + text, raw_html=True)
    write(tmp_path, "a.md", HEADER + text)
    assert len(problems(tmp_path)) == 2


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "$$\nx^2\n\nafter",
            (
                "5: error: this $$ stands alone. A formula is between two of "
                "them, with an empty line above and below"
            ),
        ),
        (
            "> \\begin{aling}\n> a &= b\n> \\end{aling}",
            (
                "5: error: \\begin{aling} can't start a formula. Did you mean "
                "'align'?"
            ),
        ),
        (
            "text\n\n\\begin{align}\na &= b",
            "7: error: this \\begin{align} has no \\end{align}",
        ),
        (
            "$$\na\n\\href{https://example.com}{x}\n$$",
            (
                "7: error: this formula has a mistake: \\href is not possible "
                "here"
            ),
        ),
        (
            "$\\includegraphics{x.png}$",
            (
                "5: error: this formula has a mistake: \\includegraphics is "
                "not possible here"
            ),
        ),
        (
            "$\\href{:x}{y}$",
            (
                "5: error: this formula has a mistake: a part of it can't be "
                "shown"
            ),
        ),
    ],
)
def test_latex_never_looks_broken(
    tmp_path: pathlib.Path, text: str, message: str
) -> None:
    write(tmp_path, "a.md", HEADER + text)
    assert problems(tmp_path) == [f"posts/a.md:{message}"]


@pytest.mark.parametrize(
    "text",
    [
        "Bash writes its own number as $$ here.",
        "`$$` and `\\begin{x}`",
        "$$\nx\n$$",
        "$$x$$\n\n$$\ny\n$$",
        "$\\textcolor{#cc0000}{x}$",
        "a \\begin{x} b",
    ],
)
def test_text_that_looks_like_latex_is_fine(
    tmp_path: pathlib.Path, text: str
) -> None:
    read_one(tmp_path, HEADER + text)


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        ('title: "hello\ndate: 2026-01-01', "2: error: this quote is never"),
        ("title:hello\ndate: 2026-01-01", "2: error: there is no space after"),
        (
            "title: a\ndate:2026-01-01\ncard: sage",
            "3: error: there is no space after 'date:'",
        ),
        (
            "title: a\ntags: [a, b\ndate: 2026-01-01",
            "3: error: this bracket is never closed",
        ),
        (
            "title: a\ndate: 2026-01-01\nsummary: 'it's here'",
            "4: error: this can't be read",
        ),
        (
            "title: a\ndate: 2026-01-01\nsummary: one: two",
            "4: error: this can't be read: text with a colon in it needs \"q",
        ),
    ],
)
def test_mistakes_are_reported_where_they_are(
    tmp_path: pathlib.Path, lines: str, message: str
) -> None:
    write(tmp_path, "a.md", f"---\n{lines}\n---\nx")
    assert problems(tmp_path)[0].startswith(f"posts/a.md:{message}")


def test_a_summary_needs_no_spaces(tmp_path: pathlib.Path) -> None:
    for text in ("これは日本語です。" * 40, "你好 " + "很长" * 200):
        summary = read_one(tmp_path, HEADER + text).summary
        assert summary == text[:159] + "…"
    summary = read_one(tmp_path, HEADER + "some words " * 40).summary
    assert len(summary) <= 160
    assert summary.endswith(("some…", "words…"))


def test_headings_and_addresses_keep_vowel_signs(
    tmp_path: pathlib.Path,
) -> None:
    write(tmp_path, "हिन्दी.md", HEADER + "## हिन्दी में\n\n## i ❤️ it")
    library = read(tmp_path)
    assert library.problems == ()
    (post,) = library.visible(NOW)
    ids = [heading.id for heading in post.document.headings]
    assert ids == ["हिन्दी-में", "i-it"]


def test_a_folder_that_can_not_be_read_is_reported(
    tmp_path: pathlib.Path,
) -> None:
    (tmp_path / "posts").write_text("this is a file", "utf-8")
    with pytest.raises(errors.BlogError, match="can't be read"):
        read(tmp_path)


def test_a_misspelled_drawing_is_recognized(tmp_path: pathlib.Path) -> None:
    write(tmp_path, "a.md", f"{HEADER}```mermiad\ngraph LR\na --> b\n```")
    assert "Did you mean 'mermaid'?" in problems(tmp_path)[0]
    post = read_one(tmp_path, f"{HEADER}```Mermaid\ngraph LR\na --> b\n```")
    assert "drawing" in post.document.html


def test_a_search_with_many_letters_is_quick(tmp_path: pathlib.Path) -> None:
    post = read_one(tmp_path, HEADER)
    words = "a test takes time to tell that this text is too tedious " * 130
    long = dataclasses.replace(post.document, text=words)
    index = search.Index(
        dataclasses.replace(post, file=str(number), document=long)
        for number in range(100)
    )
    for query in ("t " * 10, "t_ _t T t__ te tes TEST tést t", "t i a"):
        start = time.perf_counter()
        found = index.find(query)
        matches = index.mark(query, found[:10])
        # It took more than five seconds once.
        assert time.perf_counter() - start < 1
        assert len(found) == 100
        assert search.START in matches[0].text
