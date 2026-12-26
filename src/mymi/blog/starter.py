"""Starts a new blog in a folder."""

import datetime as dt
import pathlib
import re
from typing import Final
import unicodedata

import yaml

from mymi import errors
from mymi.blog import header
from mymi.blog import settings

_SETTINGS: Final = """\
title = "my blog"
description = ""  # one line for search engines and shared links
intro = "This blog is new."  # one or two sentences about you
author = ""

url = "http://localhost:8000"  # the real address, once there is one
timezone = "UTC"  # such as "Europe/Paris"
theme = "ascii"  # ascii, simple, printout, kiwi or bitmap
"""

_POST: Final = """\
---
title: the first post
date: {date}
summary: every file in posts is a post
---

This post is the file `posts/hello.md`. Change it, or delete it and write
your own.
"""


def create(root: pathlib.Path) -> None:
    """Makes a folder with settings, one post and a place for pictures.

    Posts that are already in the folder stay as they are. Then there is
    no first post.

    Raises:
        errors.BlogError: The folder has a blog already, or can't be
            written to.
    """
    try:
        exists = (root / settings.FILE_NAME).exists()
        if not exists:
            _fill(root)
    except OSError as error:
        raise errors.BlogError(
            f"can't write {error.filename or root}: {error.strerror}"
        ) from error
    if exists:
        raise errors.BlogError(
            f"there is already a blog in {root}. Choose another folder"
        )


def add_post(root: pathlib.Path, title: str, now: dt.datetime) -> str:
    """Starts a post as a draft, and returns the name of its file.

    Args:
        root: The folder of the blog.
        title: The title. The name of the file comes from it.
        now: The date of the post.

    Raises:
        errors.BlogError: There is such a post already, or the title
            can't become an address.
    """
    title = " ".join(title.split())
    name = _slug(title)
    if not name:
        raise errors.BlogError("a title needs at least one letter or digit")
    if name in header.TAKEN:
        raise errors.BlogError(
            f"the blog needs the address /{name} itself. Choose another title"
        )
    path = root / "posts" / f"{name}.md"
    # YAML knows when a title needs quotes.
    line = yaml.safe_dump({"title": title}, allow_unicode=True, width=10**6)
    try:
        path.parent.mkdir(exist_ok=True)
        with path.open("x", encoding="utf-8") as file:
            file.write(
                f"---\n{line}date: {now:%Y-%m-%d}\ndraft: true\n---\n\n"
            )
    except FileExistsError:
        raise errors.BlogError(
            f"there is already a post in {path}. Choose another title"
        ) from None
    except OSError as error:
        raise errors.BlogError(
            f"can't write {error.filename or path}: {error.strerror}"
        ) from error
    return str(path)


def _slug(title: str) -> str:
    """Turns a title into an address, such as `my-first-bot`."""
    # An accent becomes a sign of its own, and is left out.
    split = unicodedata.normalize("NFKD", title.casefold())
    plain = re.sub(r"['\u2019\u0300-\u036f]", "", split)
    words = re.split(r"[\W_]+", unicodedata.normalize("NFC", plain))
    return "-".join(filter(None, words))


def _fill(root: pathlib.Path) -> None:
    posts = root / "posts"
    posts.mkdir(parents=True, exist_ok=True)
    (root / settings.STATIC).mkdir(exist_ok=True)
    if not any(posts.iterdir()):
        today = dt.datetime.now(dt.UTC).date()
        _write(posts / "hello.md", _POST.format(date=today))
    # This file makes the folder a blog. It comes last, so that you can
    # try again if something above goes wrong.
    _write(root / settings.FILE_NAME, _SETTINGS)


def _write(path: pathlib.Path, text: str) -> None:
    """Writes a new file, and never replaces one."""
    with path.open("x", encoding="utf-8") as file:
        file.write(text)
