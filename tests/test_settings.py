"""Tests for reading `mymi.toml`."""

import datetime as dt
import pathlib
import zoneinfo

import pytest

from mymi import errors
from mymi.blog import settings

EVERYTHING = """
title = "artykiwi"
description = "notes about bits"
url = "https://example.com/"
author = "arty"
language = "pt-BR"
timezone = "Europe/Paris"
theme = "kiwi"
art = "arty|kiwi"
tagline = "1U << 31"
intro = "I write Python."
avatar = "me.jpg"
avatar_alt = "a green scarf"
posts_per_page = 5
visitors = true
custom_css = "css/mine.css"
raw_html = true

[[links]]
title = "github"
url = "https://github.com/artyyykiwi"

[[links]]
title = "mail"
url = "mailto:me@example.com"

[redirects]
"/pong" = "/ping"
"/chat" = "https://example.com/invite"
"""


def read(root: pathlib.Path, text: str, **environ: str) -> settings.Settings:
    (root / "mymi.toml").write_text(text, "utf-8")
    return settings.load(root, environ)


def mistake(root: pathlib.Path, text: str, **environ: str) -> str:
    with pytest.raises(errors.BlogError) as caught:
        read(root, text, **environ)
    message = str(caught.value)
    assert "\n" not in message
    return message


def test_an_empty_file_gives_the_defaults(tmp_path: pathlib.Path) -> None:
    assert read(tmp_path, "") == settings.Settings(
        title="my blog",
        description="",
        url="http://localhost:8000",
        author="",
        language="en",
        timezone=dt.UTC,
        theme="ascii",
        art="",
        tagline="",
        intro="",
        avatar="",
        avatar_alt="",
        posts_per_page=10,
        visitors=False,
        links=(),
        redirects={},
        custom_css="",
        raw_html=False,
    )


def test_every_setting_can_be_read(tmp_path: pathlib.Path) -> None:
    (tmp_path / "static/css").mkdir(parents=True)
    (tmp_path / "static/me.jpg").touch()
    (tmp_path / "static/css/mine.css").touch()
    assert read(tmp_path, EVERYTHING) == settings.Settings(
        title="artykiwi",
        description="notes about bits",
        url="https://example.com",
        author="arty",
        language="pt-BR",
        timezone=zoneinfo.ZoneInfo("Europe/Paris"),
        theme="kiwi",
        art="arty|kiwi",
        tagline="1U << 31",
        intro="I write Python.",
        avatar="me.jpg",
        avatar_alt="a green scarf",
        posts_per_page=5,
        visitors=True,
        links=(
            settings.Link(title="github", url="https://github.com/artyyykiwi"),
            settings.Link(title="mail", url="mailto:me@example.com"),
        ),
        redirects={"/pong": "/ping", "/chat": "https://example.com/invite"},
        custom_css="css/mine.css",
        raw_html=True,
    )


def test_utc_needs_no_list_of_time_zones(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(key: str) -> None:
        raise zoneinfo.ZoneInfoNotFoundError(key)

    monkeypatch.setattr(zoneinfo, "ZoneInfo", fail)
    assert read(tmp_path, 'timezone = "UTC"').timezone is dt.UTC


def test_a_file_from_windows_can_be_read(tmp_path: pathlib.Path) -> None:
    text = '\ufefftitle = "notes"\r\ntheme = "kiwi"\r\n'
    (tmp_path / "mymi.toml").write_bytes(text.encode())
    assert settings.load(tmp_path, {}).title == "notes"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            'theme = "kiwii"',
            "there is no theme called 'kiwii'. Did you mean 'kiwi'?",
        ),
        (
            'theme = "KIWI"',
            "there is no theme called 'KIWI'. Did you mean 'kiwi'?",
        ),
        (
            'theme = "zzz"',
            (
                "there is no theme called 'zzz'. The themes are: ascii, "
                "simple, printout, kiwi, bitmap"
            ),
        ),
        (
            'titel = "x"',
            "there is no setting called 'titel'. Did you mean 'title'?",
        ),
        (
            'timezone = "Europe/Pariss"',
            (
                "there is no time zone called 'Europe/Pariss'. Did you "
                "mean 'Europe/Paris'?"
            ),
        ),
        (
            'timezone = "BST"',
            (
                "there is no time zone called 'BST'. Time zones look like "
                "'Europe/Paris'"
            ),
        ),
        (
            'timezone = "../../etc/passwd"',
            (
                "there is no time zone called '../../etc/passwd'. Time "
                "zones look like 'Europe/Paris'"
            ),
        ),
        (
            "title = 5",
            "'title' has to be text in \"quotes\"",
        ),
        (
            "posts_per_page = 0",
            (
                "'posts_per_page' has to be a whole number, 1 or more, "
                "without quotes"
            ),
        ),
        (
            "posts_per_page = true",
            (
                "'posts_per_page' has to be a whole number, 1 or more, "
                "without quotes"
            ),
        ),
        (
            'raw_html = "yes"',
            "'raw_html' has to be true or false, without quotes",
        ),
        (
            'language = "english"',
            (
                "'language' has to be a short code such as 'en' or "
                "'pt-BR', not 'english'"
            ),
        ),
        (
            'avatar = "me.jpg"',
            "'avatar' is 'me.jpg', but there is no such file in static/",
        ),
        (
            'avatar = "photos\\new.jpg"',
            (
                "'avatar' is 'photos\\new.jpg', but there is no such file "
                "in static/"
            ),
        ),
        (
            'custom_css = "../mymi.toml"',
            (
                "'custom_css' is '../mymi.toml', but that is outside of "
                "static/. Put the file into it"
            ),
        ),
        (
            '[links]\ntitle = "x"',
            (
                "'links' has to be written as [[links]], with two "
                "brackets, above every link"
            ),
        ),
        (
            '[[links]]\ntitle = "x"\nurl = "/x"\n[[links]]\ntitle = "x"',
            "link 2: 'url' is missing",
        ),
        (
            '[[links]]\ntitle = 5\nurl = "/x"',
            "link 1: 'title' has to be text in \"quotes\"",
        ),
        (
            '[[links]]\ntitle = "x"\nurl = "javascript:alert(1)"',
            (
                "link 1: 'url' has to start with 'https://', 'mailto:' or "
                "one '/', and have no spaces, not 'javascript:alert(1)'"
            ),
        ),
        (
            '[[links]]\ntitle = "x"\nurl = "/x"\ntheme = "kiwi"',
            (
                "link 1: 'theme' is below [[links]], so it counts as a "
                "part of it. Move it above [[links]]"
            ),
        ),
        (
            '[redirects]\n"/a" = "/b"\ntheme = "kiwi"',
            (
                "'theme' is below [redirects], so it counts as a part of "
                "it. Move it above [redirects]"
            ),
        ),
        (
            '[redirects]\n"old" = "/new"',
            (
                "the old address in [redirects] has to start with one "
                "'/', and have no spaces, not 'old'"
            ),
        ),
        (
            '[redirects]\n"/old" = "new"',
            (
                "the redirect from '/old' has to go to an address in "
                "quotes that starts with one '/' or 'https://', and has "
                "no spaces"
            ),
        ),
    ],
)
def test_wrong_settings_are_explained(
    tmp_path: pathlib.Path, text: str, message: str
) -> None:
    assert mistake(tmp_path, text) == f"mymi.toml: {message}"


@pytest.mark.parametrize(
    ("text", "line", "message"),
    [
        (
            'theme = "kiwi"\ntitle = my blog\n',
            2,
            (
                "this value can't be read. Text needs straight "
                '"quotes", and true and false are written in small '
                "letters"
            ),
        ),
        (
            "raw_html = True",
            1,
            (
                "this value can't be read. Text needs straight "
                '"quotes", and true and false are written in small '
                "letters"
            ),
        ),
        (
            'title = "my blog\ntheme = "kiwi"\n',
            1,
            "a quote is missing at the end of the text",
        ),
        (
            'title = "my blog',
            1,
            "a quote is missing at the end of the text",
        ),
        (
            'title = "a"\n\ntitle = "b"\n',
            3,
            "this setting is in the file twice. Remove one",
        ),
        (
            '[links]\ntitle = "a"\n[links]\ntitle = "b"',
            3,
            (
                "'links' has to be written as [[links]], with two "
                "brackets, above every link"
            ),
        ),
        (
            '[links]\ntitle = "a"\n[[links]]\ntitle = "b"',
            3,
            (
                "'links' has to be written as [[links]], with two "
                "brackets, above every link"
            ),
        ),
        (
            "[redirects]\n[redirects]",
            2,
            "this section is in the file twice. Put everything into one",
        ),
        (
            'theme = "kiwi"\ntitle',
            2,
            (
                "this is not valid TOML: Expected '=' after a key in a "
                "key/value pair"
            ),
        ),
    ],
)
def test_wrong_toml_is_explained_with_its_line(
    tmp_path: pathlib.Path, text: str, line: int, message: str
) -> None:
    assert mistake(tmp_path, text) == f"mymi.toml:{line}: {message}"


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("posts_per_page = " + "9" * 5000, id="digits"),
        pytest.param("links = " + "[" * 5000, id="brackets"),
        pytest.param('avatar = "a\\u0000"', id="nothing"),
        pytest.param(f'avatar = "{"a" * 300}"', id="long name"),
        pytest.param('avatar = "."', id="folder"),
    ],
)
def test_strange_values_are_explained_too(
    tmp_path: pathlib.Path, text: str
) -> None:
    assert mistake(tmp_path, text).startswith("mymi.toml: ")


def test_a_picture_can_not_be_a_link_out_of_the_folder(
    tmp_path: pathlib.Path,
) -> None:
    (tmp_path / "static").mkdir()
    (tmp_path / "secret").touch()
    (tmp_path / "static/me.jpg").symlink_to("../secret")
    assert "is outside of static/" in mistake(tmp_path, 'avatar = "me.jpg"')


def test_small_differences_do_not_matter(tmp_path: pathlib.Path) -> None:
    text = 'timezone = "utc"\n[[links]]\ntitle = "x"\nurl = "HTTPS://x.com"'
    config = read(tmp_path, text)
    assert config.timezone is dt.UTC
    assert config.links[0].url == "HTTPS://x.com"


@pytest.mark.parametrize(
    "url",
    [
        "example.com",
        "https://",
        "https://example.com/blog",
        "https://example.com?page=2",
        "https://me@example.com",
        "https://exa mple.com",
        "ftp://example.com",
    ],
)
def test_the_address_of_a_blog_has_no_path(
    tmp_path: pathlib.Path, url: str
) -> None:
    assert repr(url) in mistake(tmp_path, f'url = "{url}"')


def test_a_text_in_another_encoding_is_explained(
    tmp_path: pathlib.Path,
) -> None:
    (tmp_path / "mymi.toml").write_bytes('title = "é"'.encode("latin-1"))
    with pytest.raises(errors.BlogError, match="not text in UTF-8"):
        settings.load(tmp_path, {})


def test_a_folder_without_a_blog_is_explained(
    tmp_path: pathlib.Path,
) -> None:
    with pytest.raises(errors.BlogError, match="Start one with: mymi new"):
        settings.load(tmp_path, {})


def test_environment_variables_win(tmp_path: pathlib.Path) -> None:
    text = 'theme = "kiwi"\nurl = "http://localhost:8000"'
    config = read(
        tmp_path, text, MYMI_THEME="simple", MYMI_URL="https://example.com/"
    )
    assert config.theme == "simple"
    assert config.url == "https://example.com"


def test_an_empty_environment_variable_changes_nothing(
    tmp_path: pathlib.Path,
) -> None:
    assert read(tmp_path, 'theme = "kiwi"', MYMI_THEME="").theme == "kiwi"


def test_a_wrong_environment_variable_is_named(
    tmp_path: pathlib.Path,
) -> None:
    assert mistake(tmp_path, "", MYMI_THEME="kiwii") == (
        "MYMI_THEME: there is no theme called 'kiwii'. Did you mean 'kiwi'?"
    )
