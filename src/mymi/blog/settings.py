"""Reads `mymi.toml`, and explains the mistakes in it."""

from collections.abc import Callable, Mapping
import dataclasses
import datetime as dt
import pathlib
import re
import shlex
import tomllib
from typing import Any, Final
import urllib.parse
import zoneinfo

from mymi import errors
from mymi.web import themes

FILE_NAME: Final = "mymi.toml"
STATIC: Final = "static"

_VARIABLES: Final = {"MYMI_URL": "url", "MYMI_THEME": "theme"}
"""Environment variables, and the setting that each one replaces."""

_PLACE: Final = re.compile(r" \(at (line (?P<line>\d+), .*|end of .*)\)$")
"""Where tomllib puts the line number in its messages."""

_SITE: Final = re.compile(
    r"https?://(\[[\da-f:]+\]|[^\s/?#@:\[\]]+)(:\d{1,5})?/?", re.IGNORECASE
)
_ADDRESS: Final = re.compile(r"(https?://[^\s/]|/(?!/))\S*", re.IGNORECASE)
_MAIL: Final = re.compile(r"mailto:\S+", re.IGNORECASE)
_LANGUAGE: Final = re.compile(r"[a-z]{2,3}(-[a-z\d]{2,8})*", re.IGNORECASE)

_LINKS_HINT: Final = (
    "'links' has to be written as [[links]], with two brackets, above every "
    "link"
)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Link:
    """A link on the home page."""

    title: str
    url: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Settings:
    """Every setting of a blog, checked, with the names of the file."""

    title: str = "my blog"
    description: str = ""
    url: str = "http://localhost:8000"
    """The address of the blog, without a slash at the end."""
    author: str = ""
    language: str = "en"
    timezone: dt.tzinfo = dt.UTC

    theme: str = "ascii"
    art: str = ""
    tagline: str = ""
    intro: str = ""
    avatar: str = ""
    """A file in `static/`. It exists."""
    avatar_alt: str = ""
    posts_per_page: int = 10
    visitors: bool = False
    """Whether every page tells visitors their number."""

    links: tuple[Link, ...] = ()
    redirects: Mapping[str, str] = dataclasses.field(default_factory=dict)

    custom_css: str = ""
    """A file in `static/`. It exists."""
    raw_html: bool = False


class _WrongError(Exception):
    """A mistake that doesn't know yet which file it is in."""


def load(root: pathlib.Path, environ: Mapping[str, str]) -> Settings:
    """Reads the settings of a blog.

    Args:
        root: The folder of the blog.
        environ: The environment variables. `MYMI_URL` and `MYMI_THEME`
            win over the file. An empty one counts as not set.

    Raises:
        errors.BlogError: There is no blog in the folder, or a setting
            is wrong. The error is about the first mistake only.
    """
    values = _check(FILE_NAME, _parse(root))
    for variable, name in _VARIABLES.items():
        if value := environ.get(variable):
            values |= _check(variable, {name: value})
    settings = Settings(**values)
    _find_file(root, "avatar", settings.avatar)
    _find_file(root, "custom_css", settings.custom_css)
    return settings


def find_line(root: pathlib.Path, name: str) -> int:
    """Returns the line of a setting, or 1 if it isn't there."""
    text = (root / FILE_NAME).read_text("utf-8")
    match = re.search(rf"^[ \t]*{re.escape(name)}[ \t]*=", text, re.MULTILINE)
    return text.count("\n", 0, match.start()) + 1 if match else 1


def find_address(root: pathlib.Path, address: str) -> int:
    """Returns the line that has an address in quotes, or 1."""
    text = (root / FILE_NAME).read_text("utf-8")
    match = re.search(f"[\"']{re.escape(address)}[\"']", text)
    return text.count("\n", 0, match.start()) + 1 if match else 1


def _parse(root: pathlib.Path) -> dict[str, Any]:
    """Reads the file as plain data."""
    path = root / FILE_NAME
    try:
        # Some editors start a file with an invisible mark.
        text = path.read_text("utf-8-sig")
    except FileNotFoundError:
        raise errors.BlogError(
            f"there is no blog in {root}, because {FILE_NAME} is missing. "
            f"Start one with: mymi new {shlex.quote(str(root))}"
        ) from None
    except OSError as error:
        raise errors.BlogError(
            f"{path} can't be read: {error.strerror}"
        ) from error
    except UnicodeDecodeError as error:
        raise errors.BlogError(
            f"{FILE_NAME}: this is not text in UTF-8. Save it as UTF-8"
        ) from error
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise errors.BlogError(_explain(str(error), text)) from error
    except (ValueError, RecursionError) as error:
        raise errors.BlogError(
            f"{FILE_NAME}: a value is too long, or has too many brackets"
        ) from error


def _explain(message: str, text: str) -> str:
    """Turns a message of tomllib into one with a line and a hint."""
    lines = text.splitlines()
    place = _PLACE.search(message)
    number = int(place["line"]) if place and place["line"] else len(lines)
    reason = _PLACE.sub("", message)
    if lines[number - 1].lstrip().startswith(("[links]", "[[links]]")):
        hint = _LINKS_HINT
    elif reason.startswith("Cannot declare"):
        hint = "this section is in the file twice. Put everything into one"
    elif reason == "Cannot overwrite a value":
        hint = "this setting is in the file twice. Remove one"
    elif reason.startswith(("Illegal character '\\n'", "Unterminated")):
        hint = "a quote is missing at the end of the text"
    elif reason == "Invalid value":
        hint = (
            'this value can\'t be read. Text needs straight "quotes", '
            "and true and false are written in small letters"
        )
    else:
        hint = f"this is not valid TOML: {reason}"
    return f"{FILE_NAME}:{number}: {hint}"


def _check(place: str, values: Mapping[str, object]) -> dict[str, Any]:
    """Checks settings that all come from the same place."""
    try:
        return {name: _check_one(name, values[name]) for name in values}
    except _WrongError as error:
        raise errors.BlogError(f"{place}: {error}") from error


def _check_one(name: str, value: object) -> object:
    if name not in _CHECKS:
        everything = f"The settings are: {', '.join(_CHECKS)}"
        raise _WrongError(errors.unknown("setting", name, _CHECKS, everything))
    return _CHECKS[name](name, value)


def _find_file(root: pathlib.Path, name: str, value: str) -> None:
    """Makes sure that a file named in a setting is in `static/`."""
    if not value:
        return
    mistake = f"{FILE_NAME}: '{name}' is {value!r}, but"
    try:
        folder = (root / STATIC).resolve()
        path = (folder / value).resolve()
        path.open("rb").close()
    except FileNotFoundError:
        raise errors.BlogError(
            f"{mistake} there is no such file in {STATIC}/"
        ) from None
    except (OSError, RuntimeError, ValueError) as error:
        raise errors.BlogError(
            f"{mistake} it can't be read: {error}"
        ) from error
    if not path.is_relative_to(folder):
        raise errors.BlogError(
            f"{mistake} that is outside of {STATIC}/. Put the file into it"
        )


def _text(name: str, value: object) -> str:
    if not isinstance(value, str):
        raise _WrongError(f"'{name}' has to be text in \"quotes\"")
    return value


def _switch(name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise _WrongError(f"'{name}' has to be true or false, without quotes")
    return value


def _count(name: str, value: object) -> int:
    # To Python, true is a number too.
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise _WrongError(
            f"'{name}' has to be a whole number, 1 or more, without quotes"
        )
    return value


def _site(name: str, value: object) -> str:
    text = _text(name, value)
    try:
        # It looks closer at names such as [::1].
        name_is_fine = bool(urllib.parse.urlsplit(text).hostname)
    except ValueError:
        name_is_fine = False
    if not name_is_fine or not _SITE.fullmatch(text):
        raise _WrongError(
            f"'{name}' has to be an address such as 'https://example.com', "
            f"with nothing after the name, not {text!r}"
        )
    return text.rstrip("/")


def _language(name: str, value: object) -> str:
    text = _text(name, value)
    if not _LANGUAGE.fullmatch(text):
        raise _WrongError(
            f"'{name}' has to be a short code such as 'en' or 'pt-BR', "
            f"not {text!r}"
        )
    return text


def _timezone(name: str, value: object) -> dt.tzinfo:
    text = _text(name, value)
    if text.casefold() == "utc":
        # Works on computers without a list of time zones too.
        return dt.UTC
    try:
        return zoneinfo.ZoneInfo(text)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        # Short names are left out. MST is close to BST as a word, but
        # not as a time. The names in Etc have their signs reversed.
        places = [
            zone
            for zone in zoneinfo.available_timezones()
            if "/" in zone and not zone.startswith("Etc/")
        ]
        example = "Time zones look like 'Europe/Paris'"
        raise _WrongError(
            errors.unknown("time zone", text, places, example)
        ) from None


def _theme(name: str, value: object) -> str:
    text = _text(name, value)
    if text not in themes.THEMES:
        everything = f"The themes are: {', '.join(themes.THEMES)}"
        raise _WrongError(
            errors.unknown("theme", text, themes.THEMES, everything)
        )
    return text


def _links(_: str, value: object) -> tuple[Link, ...]:
    if not isinstance(value, list) or not all(
        isinstance(entry, dict) for entry in value
    ):
        raise _WrongError(_LINKS_HINT)
    return tuple(
        _link(number, entry) for number, entry in enumerate(value, start=1)
    )


def _link(number: int, entry: Mapping[str, object]) -> Link:
    try:
        return _read_link(entry)
    except _WrongError as error:
        raise _WrongError(f"link {number}: {error}") from error


def _read_link(entry: Mapping[str, object]) -> Link:
    known = [field.name for field in dataclasses.fields(Link)]
    for name in entry:
        if name not in known:
            _refuse_moved(name, "[[links]]")
            raise _WrongError(
                errors.unknown(
                    "setting for links", name, known, "Use 'title' and 'url'"
                )
            )
    for name in known:
        if name not in entry:
            raise _WrongError(f"'{name}' is missing")
    title = _text("title", entry["title"])
    url = _text("url", entry["url"])
    if not _ADDRESS.fullmatch(url) and not _MAIL.fullmatch(url):
        raise _WrongError(
            "'url' has to start with 'https://', 'mailto:' or one '/', and "
            f"have no spaces, not {url!r}"
        )
    return Link(title=title, url=url)


def _redirects(name: str, value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        raise _WrongError(f"'{name}' has to be written as [{name}]")
    redirects = {}
    for old, new in value.items():
        if not _ADDRESS.fullmatch(old) or not old.startswith("/"):
            _refuse_moved(old, f"[{name}]")
            raise _WrongError(
                f"the old address in [{name}] has to start with one '/', "
                f"and have no spaces, not {old!r}"
            )
        if not isinstance(new, str) or not _ADDRESS.fullmatch(new):
            raise _WrongError(
                f"the redirect from {old!r} has to go to an address in "
                "quotes that starts with one '/' or 'https://', and has no "
                "spaces"
            )
        redirects[old] = new
    return redirects


def _refuse_moved(name: str, section: str) -> None:
    """Explains a setting that ended up in a section by accident."""
    if name in _CHECKS:
        raise _WrongError(
            f"'{name}' is below {section}, so it counts as a part of it. "
            f"Move it above {section}"
        )


_CHECKS: Final[Mapping[str, Callable[[str, object], object]]] = {
    "title": _text,
    "description": _text,
    "url": _site,
    "author": _text,
    "language": _language,
    "timezone": _timezone,
    "theme": _theme,
    "art": _text,
    "tagline": _text,
    "intro": _text,
    "avatar": _text,
    "avatar_alt": _text,
    "posts_per_page": _count,
    "visitors": _switch,
    "links": _links,
    "redirects": _redirects,
    "custom_css": _text,
    "raw_html": _switch,
}
"""Every setting, and the function that checks it."""
