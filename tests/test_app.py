"""Tests for the pages, without a real server."""

import pathlib

from litestar import testing
import pytest

from mymi import app
from mymi import errors
from mymi import settings


def test_the_home_page_shows_the_title(blog: pathlib.Path) -> None:
    with testing.TestClient(app.create_app(blog)) as client:
        answer = client.get("/")
    assert answer.status_code == 200
    assert answer.headers["content-type"] == "text/html; charset=utf-8"
    assert "<h1>my blog</h1>" in answer.text


def test_the_home_page_shows_the_settings(blog: pathlib.Path) -> None:
    (blog / "mymi.toml").write_text(
        'language = "fr"\ndescription = "des notes"\nintro = "Salut."',
        "utf-8",
    )
    with testing.TestClient(app.create_app(blog)) as client:
        page = client.get("/").text
        assert client.get("/static/layout.css").status_code == 200
    assert '<html lang="fr">' in page
    assert '<meta name="description" content="des notes">' in page
    assert '<p class="tagline">des notes</p>' in page
    assert "<p>Salut.</p>" in page
    assert 'href="/static/layout.css"' in page


def test_the_tagline_wins_over_the_description(blog: pathlib.Path) -> None:
    (blog / "mymi.toml").write_text(
        'description = "notes"\ntagline = "1U"', "utf-8"
    )
    with testing.TestClient(app.create_app(blog)) as client:
        assert '<p class="tagline">1U</p>' in client.get("/").text


@pytest.mark.parametrize("theme", settings.THEMES)
def test_the_page_uses_only_the_chosen_theme(
    blog: pathlib.Path, monkeypatch: pytest.MonkeyPatch, theme: str
) -> None:
    monkeypatch.setenv("MYMI_THEME", theme)
    with testing.TestClient(app.create_app(blog)) as client:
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
    with testing.TestClient(app.create_app(blog)) as client:
        page = client.get("/").text
    assert "<script" not in page
    assert "<b>" not in page
    assert "&lt;script&gt;" in page


def test_another_server_finds_the_blog_through_a_variable(
    blog: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MYMI_ROOT", str(blog))
    with testing.TestClient(app.create_app()) as client:
        assert client.get("/").status_code == 200


def test_a_missing_variable_is_explained() -> None:
    with pytest.raises(errors.BlogError, match="MYMI_ROOT is not set"):
        app.create_app()
