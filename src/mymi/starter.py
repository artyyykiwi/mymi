"""Starts a new blog in a folder."""

import datetime as dt
import pathlib
from typing import Final

from mymi import errors
from mymi import settings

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
