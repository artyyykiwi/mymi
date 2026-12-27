"""Tests for the pages, without a real server."""

import datetime as dt
import io
import pathlib
import re
from xml.etree import ElementTree as ET

from litestar import testing
from litestar import types
from PIL import Image
import pytest

from mymi import errors
from mymi.web import app
from mymi.web import assets
from mymi.web import site
from mymi.web import themes

STATIC = assets.find_root()
NOW = dt.datetime(2026, 12, 26, 12, tzinfo=dt.UTC)


def write(root: pathlib.Path, name: str, header: str, body: str = "") -> None:
    path = root / "posts" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{header}\n---\n{body}", "utf-8")


def open_blog(
    root: pathlib.Path, now: dt.datetime | None = None
) -> testing.TestClient[types.ASGIApp]:
    """Returns a browser for the blog, at any time."""
    blog = site.read(root, {})
    assert not blog.library.problems
    if now:
        blog.clock = lambda: now
    return testing.TestClient(app.create_app(blog))


@pytest.fixture
def three(blog: pathlib.Path) -> pathlib.Path:
    """Returns a blog with a live post, a draft and a scheduled post."""
    (blog / "posts/hello.md").unlink()
    write(blog, "live", "title: a live one\ndate: 2026-12-25\ntags: [python]")
    write(
        blog,
        "secret",
        "title: a secret\ndate: 2026-12-24\ndraft: true\ntags: [attic]",
    )
    write(blog, "later", "title: a later one\ndate: 2026-12-26 21:00")
    return blog


def test_the_home_page_shows_the_title_and_the_posts(
    blog: pathlib.Path,
) -> None:
    with open_blog(blog) as client:
        answer = client.get("/")
    assert answer.status_code == 200
    assert answer.headers["content-type"] == "text/html; charset=utf-8"
    assert ">my blog</h1>" in answer.text
    assert '<a href="/hello">the first post</a>' in answer.text


def test_the_home_page_shows_the_settings(blog: pathlib.Path) -> None:
    (blog / "static/me.jpg").touch()
    (blog / "static/mine.css").touch()
    (blog / "mymi.toml").write_text(
        'language = "fr"\ndescription = "des notes"\nintro = "Salut."\n'
        'avatar = "me.jpg"\navatar_alt = "moi"\ncustom_css = "mine.css"\n'
        '[[links]]\ntitle = "ailleurs"\nurl = "https://example.com"',
        "utf-8",
    )
    with open_blog(blog) as client:
        page = client.get("/").text
        assert client.get(f"{STATIC}/layout.css").status_code == 200
        assert client.get("/files/mine.css").status_code == 200
    assert '<html lang="fr">' in page
    assert '<meta name="description" content="des notes">' in page
    assert '<p class="tagline">des notes</p>' in page
    assert ">Salut.</p>" in page
    assert '<img src="/files/me.jpg" alt="moi"' in page
    assert '<a href="https://example.com">ailleurs</a>' in page
    assert f'href="{STATIC}/layout.css"' in page
    # The styles of the owner come last, so that they win.
    assert page.index("/files/mine.css") > page.index(f"{STATIC}/themes/")


def test_the_tagline_wins_over_the_description(blog: pathlib.Path) -> None:
    (blog / "mymi.toml").write_text(
        'description = "notes"\ntagline = "1U"', "utf-8"
    )
    with open_blog(blog) as client:
        assert '<p class="tagline">1U</p>' in client.get("/").text


@pytest.mark.parametrize("theme", themes.THEMES)
def test_the_page_uses_only_the_chosen_theme(
    blog: pathlib.Path, theme: str
) -> None:
    (blog / "mymi.toml").write_text(f'theme = "{theme}"', "utf-8")
    with open_blog(blog) as client:
        page = client.get("/").text
        for address in ("/", "/hello", "/search", "/nothing"):
            usual = client.get(address).text
            asked = client.get(
                f"{address}?theme=kiwi",
                headers={"Cookie": "theme=kiwi", "Theme": "kiwi"},
            )
            assert asked.text == usual
            assert "set-cookie" not in asked.headers
        styles = client.get(f"{STATIC}/themes/{theme}.css")
    assert page.count(f"{STATIC}/themes/") == 1
    assert f'href="{STATIC}/themes/{theme}.css"' in page
    assert styles.headers["content-type"].startswith("text/css")


def test_html_in_a_setting_is_shown_as_text(blog: pathlib.Path) -> None:
    (blog / "mymi.toml").write_text(
        "title = '<script>alert(1)</script>'\ndescription = '\"><b>'",
        "utf-8",
    )
    with open_blog(blog) as client:
        page = client.get("/").text
    assert "<script>" not in page
    assert "<b>" not in page
    assert "&lt;script&gt;" in page


def test_a_post_has_a_page(blog: pathlib.Path) -> None:
    write(
        blog,
        "ping",
        "title: a bot\ndate: 2026-12-25\nupdated: 2026-12-26\n"
        "tags: [phobos, python]\nauthor: arty",
        "One.\n\n## the trip\n\nTwo.",
    )
    with open_blog(blog) as client:
        page = client.get("/ping").text
    assert "<title>a bot - my blog</title>" in page
    assert '<meta name="description" content="One. Two.">' in page
    assert "<h1>a bot</h1>" in page
    assert ">2026.12.25</time>" in page
    assert ">2026.12.26</time>" in page
    assert "<p>arty</p>" in page
    assert "1 min to read" in page
    assert '<li><a href="#the-trip">the trip</a></li>' in page
    assert '<a href="/tags/python">python</a>' in page
    assert 'next: <a href="/hello">the first post</a>' in page


def test_a_post_can_hide_its_list_of_headings(blog: pathlib.Path) -> None:
    header = "title: a\ndate: 2026-12-25\ntoc: false"
    write(blog, "ping", header, "## the trip")
    with open_blog(blog) as client:
        assert 'href="#the-trip">the trip<' not in client.get("/ping").text


def test_a_topic_shows_its_posts_only(three: pathlib.Path) -> None:
    write(three, "other", "title: other\ndate: 2026-12-20\ntags: [c++ & c]")
    with open_blog(three, NOW) as client:
        python = client.get("/tags/python").text
        strange = client.get("/tags/c%2B%2B%20%26%20c")
        assert client.get("/tags/nothing").status_code == 404
        home = client.get("/").text
    assert "a live one" in python
    assert ">other</a>" not in python
    chosen = re.findall(r'<a [^>]*href="([^"]*)"[^>]* aria-current', python)
    assert chosen == ["/tags/python"]
    assert ">other</a>" in strange.text
    assert 'href="/tags/c%2B%2B%20%26%20c"' in home


def test_drafts_and_scheduled_posts_stay_hidden(three: pathlib.Path) -> None:
    with open_blog(three, NOW) as client:
        home = client.get("/").text
        assert client.get("/live").status_code == 200
        assert client.get("/secret").status_code == 404
        assert client.get("/later").status_code == 404
        assert client.get("/tags/attic").status_code == 404
        assert "a secret" not in client.get("/secre").text
    assert "a live one" in home
    assert "secret" not in home
    assert "attic" not in home
    assert "later" not in home


def test_a_scheduled_post_appears_by_itself(three: pathlib.Path) -> None:
    blog = site.read(three, {})
    with testing.TestClient(app.create_app(blog)) as client:
        blog.clock = lambda: dt.datetime(2026, 12, 26, 20, 59, tzinfo=dt.UTC)
        assert client.get("/later").status_code == 404
        blog.clock = lambda: dt.datetime(2026, 12, 26, 21, 0, tzinfo=dt.UTC)
        assert client.get("/later").status_code == 200
        assert "a later one" in client.get("/").text


def test_the_time_zone_of_the_blog_decides_when(three: pathlib.Path) -> None:
    (three / "mymi.toml").write_text('timezone = "Europe/Paris"', "utf-8")
    # In Paris it is 21:00 an hour earlier than in UTC.
    evening = dt.datetime(2026, 12, 26, 20, 0, tzinfo=dt.UTC)
    with open_blog(three, evening) as client:
        assert client.get("/later").status_code == 200
    with open_blog(three, evening - dt.timedelta(minutes=1)) as client:
        assert client.get("/later").status_code == 404


def test_long_lists_have_pages(blog: pathlib.Path) -> None:
    (blog / "mymi.toml").write_text("posts_per_page = 2", "utf-8")
    for day in range(1, 5):
        write(blog, f"p{day}", f"title: day {day}\ndate: 2026-11-0{day}")
    with open_blog(blog) as client:
        pages = [client.get(f"/?page={number}").text for number in (1, 2, 3)]
        for wrong in ("0", "4", "-1", "x", "²", "", "9" * 5000):
            assert client.get(f"/?page={wrong}").status_code == 404
    assert "day 4" in pages[0]
    assert "day 3" not in pages[0]
    links = r'<a href="([^"]*)"[^>]*>(newer|older) posts</a>'
    assert [re.findall(links, page) for page in pages] == [
        [("/?page=2", "older")],
        [("/", "newer"), ("/?page=3", "older")],
        [("/?page=2", "newer")],
    ]


def test_a_blog_without_posts_has_a_home_page(blog: pathlib.Path) -> None:
    (blog / "posts/hello.md").unlink()
    with open_blog(blog) as client:
        assert client.get("/").status_code == 200


def test_a_missing_page_suggests_the_closest_post(blog: pathlib.Path) -> None:
    with open_blog(blog) as client:
        close = client.get("/helo")
        far = client.get("/%3Cscript%3E")
    assert close.status_code == 404
    assert "there is no page at /helo" in close.text
    assert 'did you mean <a href="/hello">the first post</a>?' in close.text
    assert "did you mean" not in far.text
    assert "<script>" not in far.text


def test_a_bug_shows_a_page_that_does_not_give_the_reason(
    blog: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> str:
        raise RuntimeError("the secret reason")

    monkeypatch.setattr(site.Site, "home", fail)
    with open_blog(blog) as client:
        answer = client.get("/")
    assert answer.status_code == 500
    assert "something broke" in answer.text
    assert "reason" not in answer.text


def test_a_blog_can_have_its_own_templates(blog: pathlib.Path) -> None:
    (blog / "templates").mkdir()
    (blog / "templates/missing.html").write_text("nope: {{ path }}", "utf-8")
    with open_blog(blog) as client:
        assert client.get("/x").text == "nope: /x"


def test_another_server_finds_the_blog_through_a_variable(
    blog: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MYMI_ROOT", str(blog))
    with testing.TestClient(app.create_app()) as client:
        assert client.get("/").status_code == 200


def test_another_server_gets_the_mistakes_too(
    blog: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(blog, "bad", "title: x")
    monkeypatch.setenv("MYMI_ROOT", str(blog))
    with pytest.raises(errors.BlogError, match=r"posts/bad\.md:1: error"):
        app.create_app()


def test_a_missing_variable_is_explained() -> None:
    with pytest.raises(errors.BlogError, match="MYMI_ROOT is not set"):
        app.create_app()


def test_only_pages_with_a_formula_load_the_styles_for_it(
    blog: pathlib.Path,
) -> None:
    write(blog, "maths", "title: a\ndate: 2026-12-25", "$x$")
    with open_blog(blog) as client:
        assert f"{STATIC}/katex/katex.min.css" in client.get("/maths").text
        assert "katex" not in client.get("/hello").text
        assert "katex" not in client.get("/").text
        styles = client.get(f"{STATIC}/katex/katex.min.css")
        assert styles.status_code == 200
        for font in re.findall(r"fonts/[^)]+", styles.text):
            assert client.get(f"{STATIC}/katex/{font}").status_code == 200


def test_the_ascii_theme_shows_letters_and_cards(blog: pathlib.Path) -> None:
    drawing = "```ascii\n[[x]]\n```"
    write(
        blog,
        "card",
        "title: a card\ndate: 2026-12-25\nart: ping\ncard: rose",
        f"Before.\n\n{drawing}\n\nAfter.",
    )
    with open_blog(blog) as client:
        home = client.get("/").text
        post = client.get("/card").text
    # Screen readers get the name, and not the drawing of it.
    assert '<h1 class="unseen">my blog</h1>' in home
    assert '<div class="art" aria-hidden="true">' in home
    for page in (home, post):
        assert "card-rose first" in page
        assert "<mark>x</mark>" in page
    before, band, after = re.split(r'<div class="card.*?>|</figure>', post)
    assert "<p>Before.</p>" in before
    assert "<mark>x</mark>" in band
    assert "<p>After.</p>" in after


def test_the_simple_theme_has_neither_letters_nor_cards(
    blog: pathlib.Path,
) -> None:
    (blog / "mymi.toml").write_text('theme = "simple"', "utf-8")
    header = "title: a card\ndate: 2026-12-25\nart: ping\ncard: rose"
    write(blog, "card", header, "```ascii\n[[x]]\n```")
    with open_blog(blog) as client:
        home = client.get("/").text
        post = client.get("/card").text
    assert "<mark>" not in home
    assert "<mark>x</mark>" in post
    for page in (home, post):
        assert 'class="art"' not in page
        assert "card-rose" not in page


def test_art_without_a_letter_is_a_warning(blog: pathlib.Path) -> None:
    (blog / "mymi.toml").write_text('title = "x"\nart = "caf\u00e9"', "utf-8")
    write(blog, "a", "title: a\ndate: 2026-12-25\nart: \u0142 \u0144")
    found = site.read(blog, {})
    assert [str(problem) for problem in found.problems][::2] == [
        (
            "mymi.toml:2: warning: there is no big letter for \u00e9, so "
            "'art' is not shown"
        ),
        (
            "posts/a.md:4: warning: there is no big letter for \u0142 \u0144, "
            "so 'art' is not shown"
        ),
    ]
    assert not found.has_errors
    assert ">x</h1>" in (found.home("1") or "")


ATOM = "{http://www.w3.org/2005/Atom}"
HTMX = {"HX-Request": "true"}


@pytest.fixture
def six(blog: pathlib.Path) -> pathlib.Path:
    """Returns a blog with six posts and two on every page."""
    (blog / "posts/hello.md").unlink()
    (blog / "mymi.toml").write_text(
        'title = "x"\nurl = "https://blog.example"\nposts_per_page = 2\n'
        '[redirects]\n"/old" = "/post-1"\n"/away" = "https://a.example/é"\n',
        "utf-8",
    )
    for day in range(1, 7):
        write(
            blog,
            f"post-{day}",
            f"title: number {day}\ndate: 2026-12-0{day}\ntags: [python]",
            f"A message about bots, part {day}.",
        )
    return blog


def test_a_search_marks_the_words_that_it_found(three: pathlib.Path) -> None:
    write(
        three, "text", "title: other\ndate: 2026-12-20", "Some <b> messages."
    )
    with open_blog(three, NOW) as client:
        by_title = client.get("/search?q=LIV").text
        by_text = client.get("/search?q=mess").text
        both = client.get("/search?q=mess+zzz").text
    assert '<a href="/live">a <mark>live</mark> one</a>' in by_title
    assert "/text" not in by_title
    assert "Some &lt;b&gt; <mark>messages</mark>." in by_text
    assert 'value="mess"' in by_text
    assert 'nothing found for "mess zzz". check the spelling' in (
        both.replace("&#34;", '"')
    )


def test_an_empty_search_shows_all_posts(six: pathlib.Path) -> None:
    with open_blog(six) as client:
        for address in ("/search", "/search?q=", "/search?q=%20%20"):
            page = client.get(address).text
            assert "number 6" in page
            assert '<a id="topic-0" href="/#posts" hx-get="/" aria-cur' in page


def test_a_search_has_pages_too(six: pathlib.Path) -> None:
    with open_blog(six) as client:
        first = client.get("/search?q=bots").text
        second = client.get("/search?q=bots&page=2").text
        assert client.get("/search?q=bots&page=4").status_code == 404
    assert 'href="/search?q=bots&amp;page=2"' in first
    assert 'href="/search?q=bots"' in second
    assert 'href="/search?q=bots&amp;page=3"' in second
    assert ">6 posts<" in first


@pytest.mark.parametrize(
    "query",
    [
        '"',
        "'; DROP TABLE posts; --",
        "<script>alert(1)</script>",
        "NOT AND OR NEAR(",
        "title:live *",
        "-^:{}()",
        "_",
        "\0\x02\x03",
        "🤖",
        "x" * 5000,
        "a " * 2500,
    ],
)
def test_strange_searches_are_harmless(
    three: pathlib.Path, query: str
) -> None:
    with open_blog(three, NOW) as client:
        answer = client.get("/search", params={"q": query})
        page = answer.text
    assert answer.status_code == 200
    assert "<script>alert" not in page
    assert "a secret" not in page
    assert len(page) < 10_000


def test_htmx_gets_only_the_part_that_it_needs(six: pathlib.Path) -> None:
    history = HTMX | {"HX-History-Restore-Request": "true"}
    with open_blog(six) as client:
        for address in ("/", "/?page=2", "/tags/python", "/search?q=bots"):
            whole = client.get(address)
            part = client.get(address, headers=HTMX)
            back = client.get(address, headers=history)
            assert back.text == whole.text
            assert part.text.startswith("<title>")
            assert "<html" not in part.text
            assert part.text.count('<section id="posts">') == 1
            start = whole.text.index('<section id="posts">')
            end = whole.text.index("</section>", start)
            assert whole.text[start:end] in part.text
            for answer in (whole, part, back):
                assert "HX-Request" in answer.headers["vary"]


def test_a_search_is_one_step_for_the_back_button(six: pathlib.Path) -> None:
    def ask(query: str, before: str, trigger: str = "search") -> list[str]:
        headers = HTMX | {
            "HX-Trigger": trigger,
            "HX-Current-URL": f"http://testserver.local{before}",
        }
        answer = client.get("/search", params={"q": query}, headers=headers)
        return [
            f"{name} {value}"
            for name, value in answer.headers.items()
            if name in {"hx-push-url", "hx-replace-url"}
        ]

    with open_blog(six) as client:
        assert ask("b", "/") == ["hx-push-url /search?q=b"]
        assert ask("b&é", "/search?q=b") == [
            "hx-replace-url /search?q=b%26%C3%A9"
        ]
        assert ask(" ", "/search?q=b") == ["hx-replace-url /"]
        assert ask("b", "/", "") == []


def test_drafts_and_scheduled_posts_are_nowhere(three: pathlib.Path) -> None:
    with open_blog(three, NOW) as client:
        for address in (
            "/",
            "/feed.xml",
            "/sitemap.xml",
            "/search?q=a",
            "/search",
        ):
            page = client.get(address).text
            assert "live" in page
            for word in ("secret", "later", "attic"):
                assert word not in page
        for address in (
            "/secret",
            "/secret.md",
            "/og/secret.png",
            "/tags/attic",
            "/later",
            "/later.md",
            "/og/later.png",
        ):
            assert client.get(address).status_code == 404
        nothing = client.get("/search?q=secret").text
    assert "nothing found" in nothing
    assert ">0 posts<" in nothing


def test_the_feed_has_whole_posts(blog: pathlib.Path) -> None:
    (blog / "mymi.toml").write_text(
        'title = "a & b"\nurl = "https://blog.example"\nauthor = "kim"',
        "utf-8",
    )
    # The starter post is from today, but this one has to be the newest.
    write(blog, "hello", "title: the first post\ndate: 2026-01-01")
    write(
        blog,
        "sums",
        'title: "<sums>"\ndate: 2026-12-26 12:00\nupdated: 2026-12-27',
        "$x^2$ and [more](hello.md)\x0b\n\n"
        '```frames play="go"\nfirst\n---\nlast\n```',
    )
    with open_blog(blog) as client:
        answer = client.get("/feed.xml")
    assert answer.headers["content-type"].startswith("application/atom+xml")
    feed = ET.fromstring(answer.text)  # noqa: S314 - it is ours.
    assert feed.findtext(f"{ATOM}title") == "a & b"
    assert feed.findtext(f"{ATOM}author/{ATOM}name") == "kim"
    assert feed.findtext(f"{ATOM}updated") == "2026-12-27T00:00:00+00:00"
    entry = feed.find(f"{ATOM}entry")
    assert entry is not None
    assert entry.findtext(f"{ATOM}title") == "<sums>"
    assert entry.findtext(f"{ATOM}id") == "https://blog.example/sums"
    text = entry.findtext(f"{ATOM}content") or ""
    assert "<math" in text
    assert 'href="https://blog.example/hello"' in text
    assert "last" in text
    assert "first" not in text


def test_the_feed_ends_after_twenty_posts(blog: pathlib.Path) -> None:
    for number in range(25):
        write(blog, f"p{number}", f"title: p{number}\ndate: 2026-01-01")
    with open_blog(blog) as client:
        assert client.get("/feed.xml").text.count("<entry>") == 20


def test_an_empty_blog_has_a_feed_and_a_sitemap(blog: pathlib.Path) -> None:
    (blog / "posts/hello.md").unlink()
    with open_blog(blog) as client:
        for address in ("/feed.xml", "/sitemap.xml"):
            page = client.get(address).text
            assert ET.fromstring(page) is not None  # noqa: S314


def test_the_sitemap_has_all_pages(six: pathlib.Path) -> None:
    with open_blog(six) as client:
        page = client.get("/sitemap.xml").text
        robots = client.get("/robots.txt").text
    places = [
        place.text
        for place in ET.fromstring(page).iter()  # noqa: S314
        if place.tag.endswith("loc")
    ]
    assert places == [
        "https://blog.example/",
        *(f"https://blog.example/post-{day}" for day in range(6, 0, -1)),
        "https://blog.example/tags/python",
    ]
    assert "Sitemap: https://blog.example/sitemap.xml" in robots


def test_a_post_can_be_read_as_markdown(six: pathlib.Path) -> None:
    text = "# number 1\n\nA message about bots, part 1.\n"
    with open_blog(six) as client:
        link = client.get("/post-1.md")
        asked = client.get("/post-1", headers={"Accept": "text/plain"})
        for accept in ("*/*", "text/html,*/*;q=0.8", "image/png", "strange"):
            page = client.get("/post-1", headers={"Accept": accept})
            assert "<h1>number 1</h1>" in page.text
            assert page.headers["vary"] == "Accept, Accept-Encoding"
    for answer in (link, asked):
        assert answer.text == text
        assert answer.headers["content-type"] == "text/plain; charset=utf-8"
    assert '<a href="/post-1.md">read as markdown</a>' in page.text


@pytest.mark.parametrize("theme", themes.THEMES)
def test_shared_links_have_a_picture(blog: pathlib.Path, theme: str) -> None:
    (blog / "mymi.toml").write_text(f'theme = "{theme}"', "utf-8")
    long = "a very long title with Ünïcode, пример, 日本 and 🤖 in it " * 6
    write(blog, "long", f"title: {long}\ndate: 2026-12-26\nart: ping")
    with open_blog(blog) as client:
        page = client.get("/hello").text
        for name in ("index", "hello", "long"):
            answer = client.get(f"/og/{name}.png")
            assert answer.headers["content-type"] == "image/png"
            with Image.open(io.BytesIO(answer.content)) as picture:
                assert picture.size == (1200, 630)
                assert len(picture.getcolors(1 << 20) or ()) > 3
        for name in ("hello", "nothing.png", "hello.jpg"):
            assert client.get(f"/og/{name}").status_code == 404
    assert (
        '<meta property="og:image" content="http://localhost:8000/og/hello.png">'
    ) in page


def test_old_addresses_lead_to_the_new_ones(six: pathlib.Path) -> None:
    with open_blog(six) as client:
        for old in ("/old", "/old/"):
            answer = client.get(old, follow_redirects=False)
            assert answer.status_code == 301
            assert answer.headers["location"] == "/post-1"
            assert not answer.content
        away = client.get("/away", follow_redirects=False)
        assert client.get("/older").status_code == 404
    assert away.headers["location"] == "https://a.example/%C3%A9"


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        (
            '[[links]]\ntitle = "x"\nurl = "/helo"',
            "4: error: this link goes nowhere: /helo. Did you mean '/hello'?",
        ),
        ('[redirects]\n"/a" = "/b"', "3: error: this link goes nowhere: /b"),
        (
            '[redirects]\n"/a" = "/hello#two"',
            "3: error: posts/hello.md has no part #two",
        ),
        (
            '[redirects]\n"/a" = "/draft"',
            "3: error: this link goes to a draft: posts/draft.md",
        ),
        (
            '[redirects]\n"/a" = "/late.md"',
            (
                "3: warning: this link goes nowhere until posts/late.md "
                "appears on 2999-01-01"
            ),
        ),
        (
            '[redirects]\n"/a" = "/b"\n"/b" = "/a"',
            "3: error: this redirect leads back to /a",
        ),
    ],
)
def test_dead_links_in_the_settings_are_reported(
    blog: pathlib.Path, lines: str, message: str
) -> None:
    write(blog, "draft", "title: a\ndate: 2026-12-26\ndraft: true")
    write(blog, "late", "title: a\ndate: 2999-01-01")
    (blog / "mymi.toml").write_text(f'url = "https://a.example"\n{lines}')
    assert f"mymi.toml:{message}" in site.read(blog, {}).report()


def test_links_in_the_settings_can_go_everywhere(blog: pathlib.Path) -> None:
    (blog / "static/a b.txt").touch()
    links = [
        "/",
        "/hello",
        "/hello.md#top",
        "/search?q=a",
        "/files/a%20b.txt",
        "/feed.xml",
        "/old/",
        "mailto:me@example.com",
        "https://example.com/%2F",
    ]
    (blog / "mymi.toml").write_text(
        'url = "https://a.example"\n[redirects]\n"/old/" = "/new"\n'
        '"/new" = "/hello"\n'
        + "".join(f'[[links]]\ntitle = "x"\nurl = "{url}"\n' for url in links)
    )
    assert site.read(blog, {}).problems == ()


def test_the_newest_date_is_on_every_page(six: pathlib.Path) -> None:
    (six / "mymi.toml").write_text('posts_per_page = 2\nintro = "hi"')
    with open_blog(six) as client:
        for address in ("/", "/?page=2", "/?page=3"):
            page = client.get(address).text
            assert re.findall(r'"log"><time[^>]*>([^<]*)', page) == [
                "2026.12.06"
            ]


def test_the_colours_of_cards_take_turns(six: pathlib.Path) -> None:
    (six / "mymi.toml").write_text("posts_per_page = 3")
    for day in range(1, 6):
        header = f"title: a\ndate: 2026-12-0{day}\ncard: sage"
        write(six, f"post-{day}", header)
    with open_blog(six) as client:
        pages = [client.get(f"/?page={page}").text for page in (1, 2)]
    found = [re.findall("card-sage ([a-z]+)", page) for page in pages]
    assert found == [["first", "second"], ["first", "second", "first"]]


def test_browsers_do_not_keep_a_search_for_htmx(six: pathlib.Path) -> None:
    headers = HTMX | {"HX-Trigger": "search"}
    with open_blog(six) as client:
        answer = client.get("/search?q=b", headers=headers)
        assert answer.headers["cache-control"] == "no-store"
        answer = client.get("/search?q=b", headers=HTMX)
        assert answer.headers["cache-control"] == "no-cache"


def test_strange_wishes_get_the_page(blog: pathlib.Path) -> None:
    with open_blog(blog) as client:
        for accept in (
            "text/plain;q=inf",
            "text/plain;q=x",
            "text/html;q=nan",
        ):
            page = client.get("/hello", headers={"Accept": accept})
            assert page.status_code == 200


def test_links_out_of_static_are_not_followed(blog: pathlib.Path) -> None:
    (blog / "static/in.txt").write_text("fine", "utf-8")
    (blog / "static/near.txt").symlink_to("in.txt")
    (blog / "static/out.txt").symlink_to("../mymi.toml")
    (blog / "static/more").symlink_to(blog / "posts")
    with open_blog(blog) as client:
        assert client.get("/files/near.txt").text == "fine"
        for name in ("out.txt", "more/hello.md"):
            assert client.get(f"/files/{name}").status_code == 404


def test_a_broken_template_is_a_mistake(blog: pathlib.Path) -> None:
    (blog / "templates").mkdir()
    base = blog / "templates/base.html"
    base.write_text("<p>\n{% if %}", "utf-8")
    report = site.read(blog, {}).report()
    assert "templates/base.html:2: error: this template can't be" in report
    # A mistake that only shows up later still has a page that says so.
    base.write_text("{{ nothing.at.all }}", "utf-8")
    with open_blog(blog) as client:
        answer = client.get("/")
    assert answer.status_code == 500
    assert "content-security-policy" in answer.headers
    assert "</html>" in answer.text


def test_a_title_without_big_letters_is_a_warning(blog: pathlib.Path) -> None:
    missing = "there is no big letter for é"
    for lines, is_reported in (
        ('title = "café"', True),
        ('title = "café"\nart = "cafe"', False),
        ('title = "café"\ntheme = "simple"', False),
    ):
        (blog / "mymi.toml").write_text(lines, "utf-8")
        assert (missing in site.read(blog, {}).report()) == is_reported
