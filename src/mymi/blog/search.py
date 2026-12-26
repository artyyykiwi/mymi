"""Finds posts by their words, with the full-text search of SQLite."""

from collections.abc import Iterable
import dataclasses
import re
import sqlite3
from typing import Final
import unicodedata
import weakref

from mymi import models

START: Final = "\x02"
"""Stands before a found word. Markup would not survive the escaping."""
END: Final = "\x03"

LONGEST: Final = 200
"""Letters that a search can have. The rest is ignored."""
_MOST_WORDS: Final = 10

_CREATE: Final = """
CREATE VIRTUAL TABLE posts USING fts5(
    title, summary, topics, text, tokenize = 'unicode61 remove_diacritics 2'
)
"""
# A word in the title counts most, then summary and topics.
_FIND: Final = """
SELECT rowid FROM posts
WHERE posts MATCH :words
ORDER BY bm25(posts, 10, 4, 4, 1), rowid
"""
# This takes much longer, so only the posts of one page need it.
_MARK: Final = """
SELECT
    highlight(posts, 0, :start, :end),
    highlight(posts, 1, :start, :end),
    snippet(posts, 3, :start, :end, '…', 24)
FROM posts
WHERE posts MATCH :words AND rowid = :number
"""


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Match:
    """A post that was found, with its words between START and END."""

    post: models.Post
    title: str
    text: str
    """The summary, or a part of the text if only that has the words."""


class Index:
    """Knows the words of all posts, and not who may see them."""

    def __init__(self, posts: Iterable[models.Post]) -> None:
        """Reads the words of all posts."""
        self._posts = tuple(posts)
        # `mymi dev` makes it in another thread than the one that asks.
        self._database = sqlite3.connect(":memory:", check_same_thread=False)
        weakref.finalize(self, self._database.close)
        self._database.execute(_CREATE)
        self._database.executemany(
            "INSERT INTO posts (rowid, title, summary, topics, text) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                (
                    number,
                    post.header.title,
                    post.summary,
                    " ".join(post.header.tags),
                    post.document.text,
                )
                for number, post in enumerate(self._posts)
            ),
        )

    def find(self, query: str) -> list[models.Post]:
        """Returns posts that have all words, the best one first.

        A word matches from its start: `mess` finds "message".
        """
        words = _read_words(query)
        if not words:
            return []
        rows = self._database.execute(_FIND, {"words": words})
        return [self._posts[number] for (number,) in rows]

    def mark(self, query: str, posts: Iterable[models.Post]) -> list[Match]:
        """Marks the words of a search in posts that `find` returned."""
        values = {"words": _read_words(query), "start": START, "end": END}
        matches = []
        for post in posts:
            number = self._posts.index(post)
            title, summary, text = self._database.execute(
                _MARK, {**values, "number": number}
            ).fetchone()
            only_text = START in text and START not in summary
            matches.append(
                Match(
                    post=post, title=title, text=text if only_text else summary
                )
            )
        return matches


def _read_words(query: str) -> str:
    """Writes a search in the language of SQLite."""
    words: dict[str, str] = {}
    for word in re.findall(r"\w+", query[:LONGEST])[:_MOST_WORDS]:
        # The same form that SQLite compares: no accents, no capitals.
        plain = "".join(
            sign
            for sign in unicodedata.normalize("NFKD", word).casefold()
            if not unicodedata.combining(sign)
        ).strip("_")
        if plain:
            words[plain] = word
    # Quotes make every word plain text, also `NOT` and `NEAR`. A post
    # with "message" has "mess" too, and every word costs time.
    return " ".join(
        f'"{word}"*'
        for plain, word in words.items()
        if not any(
            other != plain and other.startswith(plain) for other in words
        )
    )
