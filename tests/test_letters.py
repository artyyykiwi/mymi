"""Tests for the big letters."""

import pytest

from mymi.render import letters


def test_words_flow_inside_of_the_letters() -> None:
    art = letters.draw(
        "Ping pong", "one two, c'est \u00e9t\u00e9 \u65e5\u672c!"
    )
    assert art
    assert art.words == "one_two,_c'est_t_!_"
    for drawing in (art.wide, art.narrow):
        shape, text = drawing.shape.split("\n"), drawing.text.split("\n")
        solid = drawing.solid.split("\n")
        assert len(shape) == len(text) == len(solid)
        assert drawing.columns == max(map(len, shape))
        assert letters.INSIDE not in drawing.text
        for row, (before, after) in enumerate(zip(shape, text, strict=True)):
            assert len(before) == len(after)
            for column, sign in enumerate(before):
                place = (column + row * 5) % len(art.words)
                inside = sign == letters.INSIDE
                assert after[column] == (art.words[place] if inside else sign)


def test_there_is_a_narrow_version_for_phones() -> None:
    art = letters.draw("arty|kiwi", "x")
    assert art
    assert letters.NARROW < art.wide.columns <= letters.WIDE
    assert art.narrow.columns <= letters.NARROW
    assert len(art.narrow.text) > 100
    # The parts are below each other, with one empty line between them.
    assert art.narrow.text.split("\n").count("") == 1
    assert "" not in art.wide.text.split("\n")


def test_long_titles_are_broken_between_words() -> None:
    art = letters.draw("one two three four five", "x")
    assert art
    assert art.wide.columns <= letters.WIDE
    assert "" in art.wide.text.split("\n")


def test_a_short_word_needs_only_one_version() -> None:
    art = letters.draw("bits", "x")
    assert art
    assert art.wide == art.narrow
    assert art == letters.draw("bits|", "x")


@pytest.mark.parametrize(
    "text", ["abcdefghijklm", "nopqrstuvwxyz", "0123456789"]
)
def test_letters_and_digits_are_there(text: str) -> None:
    assert letters.draw(text, "x")
    assert letters.draw(text.upper(), "x")


@pytest.mark.parametrize("text", ["", " ", "|", "\u00e9", "ping \u65e5"])
def test_nothing_is_drawn_without_the_letters(text: str) -> None:
    assert letters.draw(text, "x") is None


def test_missing_letters_are_named_once() -> None:
    assert letters.find_missing("a|b \u00e9\u00e9\u0142") == "\u00e9\u0142"
