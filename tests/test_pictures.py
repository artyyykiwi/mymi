"""Tests for the pictures of shared links."""

import io

from PIL import Image
import pytest

from mymi.render import letters
from mymi.web import pictures
from mymi.web import themes

COLOURS = themes.read_colours("ascii")


def draw(title: str, art: letters.Art | None = None) -> bytes:
    words = pictures.Words(title=title, blog="my blog", art=art)
    return pictures.draw(words, COLOURS)


def measure(title: str) -> int:
    """Returns how far a short title reaches to the right."""
    with Image.open(io.BytesIO(draw(title))) as picture:
        box = picture.crop((0, 0, 1200, 200)).point(lambda x: x > 99).getbbox()
    assert box
    return box[2]


def test_a_title_keeps_its_spaces() -> None:
    assert measure("a b c") == measure("abbbc") == measure("a   b c")


@pytest.mark.parametrize("sign", ["ł", "é", "д", "λ", "→"])
def test_other_alphabets_are_written(sign: str) -> None:
    assert draw(f"a{sign}") != draw("a")
    assert measure(f"a{sign}") > measure("a") + 20


def test_letters_without_a_font_are_left_out() -> None:
    assert draw("a🤖日") == draw("a")


def test_pictures_are_the_same_on_every_computer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    here = draw("a file, a whole bot → done")
    # Small servers don't have this library.
    monkeypatch.setattr("PIL.ImageFont.core.HAVE_RAQM", False)
    assert draw("a file, a whole bot → done") == here


def test_long_titles_stay_on_the_picture() -> None:
    for title in ("word " * 200, "w" * 1000):
        with Image.open(io.BytesIO(draw(title))) as picture:
            inside = picture.crop((60, 60, 1140, 570))
            page = Image.new("RGB", picture.size, COLOURS["page"])
            page.paste(inside, (60, 60))
            assert page.tobytes() == picture.convert("RGB").tobytes()


def test_big_letters_are_on_the_picture() -> None:
    art = letters.draw("ping", "words")
    assert len(draw("a title", art)) > 2 * len(draw("a title"))
