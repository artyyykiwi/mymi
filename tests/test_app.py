"""Tests for the pages, without a real server."""

import datetime as dt
import pathlib
import re

import litestar
from litestar import testing
import pytest

from mymi import errors
from mymi.web import app
from mymi.web import site
from mymi.web import themes

NOW = dt.datetime(2026, 12, 26, 12, tzinfo=dt.UTC)


def write(root: pathlib.Path, name: str, header: str, body: str = "") -> None:
    path = root / "posts" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{header}\n---\n{body}", "utf-8")


def open_blog(
    root: pathlib.Path, now: dt.datetime | None = None
) -> testing.TestClient[litestar.Litestar]:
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
        assert client.get("/static/layout.css").status_code == 200
        assert client.get("/files/mine.css").status_code == 200
    assert '<html lang="fr">' in page
    assert '<meta name="description" content="des notes">' in page
    assert '<p class="tagline">des notes</p>' in page
    assert ">Salut.</p>" in page
    assert '<img src="/files/me.jpg" alt="moi"' in page
    assert '<a href="https://example.com">ailleurs</a>' in page
    assert 'href="/static/layout.css"' in page
    # The styles of the owner come last, so that they win.
    assert page.index("/files/mine.css") > page.index("/static/themes/")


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
        page = client.get("/?theme=kiwi").text
        styles = client.get(f"/static/themes/{theme}.css")
    assert page.count("/static/themes/") == 1
    assert f'href="/static/themes/{theme}.css"' in page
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
    assert '<a href="/tags/python" aria-current="true">' in python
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
    assert '<a href="/?page=2">older posts</a>' in pages[0]
    assert "newer posts" not in pages[0]
    assert '<a href="/">newer posts</a>' in pages[1]
    assert '<a href="/?page=3">older posts</a>' in pages[1]
    assert '<a href="/?page=2">newer posts</a>' in pages[2]
    assert "older posts" not in pages[2]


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
        assert "/static/katex/katex.min.css" in client.get("/maths").text
        assert "katex" not in client.get("/hello").text
        assert "katex" not in client.get("/").text
        styles = client.get("/static/katex/katex.min.css")
        assert styles.status_code == 200
        for font in re.findall(r"fonts/[^)]+", styles.text):
            assert client.get(f"/static/katex/{font}").status_code == 200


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
    assert '<h1 class="name band">x</h1>' in (found.home("1") or "")
