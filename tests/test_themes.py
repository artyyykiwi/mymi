"""Tests for the themes: what is readable, and what moves."""

import html
import re

from PIL import ImageColor
import pytest

from mymi import models
from mymi.render import scenes
from mymi.web import themes

STYLES = themes.STYLES
ENOUGH = 4.5

# These lie behind a text, or are only lines.
BACKGROUNDS = {"found": "found-back", "chosen-text": "chosen"}
BACKGROUNDS["active-text"] = "active"
NO_TEXT = {"page", "line", "search-line", *BACKGROUNDS.values()}

type Colour = tuple[float, ...]


def mix(colour: str, below: Colour) -> Colour:
    """Returns what a colour looks like on another one."""
    *parts, alpha = (*ImageColor.getrgb(colour), 255)[:4]
    return tuple(
        (part * alpha + under * (255 - alpha)) / 255
        for part, under in zip(parts, below, strict=True)
    )


def light(colour: Colour) -> float:
    """Returns the relative luminance, as WCAG 2 defines it."""
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
        for part in (part / 255 for part in colour)
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(text: Colour, page: Colour) -> float:
    dark, bright = sorted((light(text), light(page)))
    return (bright + 0.05) / (dark + 0.05)


def test_the_contrast_is_measured_right() -> None:
    black, white = (0.0, 0.0, 0.0), (255.0, 255.0, 255.0)
    assert contrast(black, white) == pytest.approx(21)
    grey = mix("#767676", white)
    assert contrast(grey, white) == pytest.approx(4.54, abs=0.01)
    assert mix("#FFFFFF00", black) == black


@pytest.mark.parametrize("theme", themes.THEMES)
def test_every_text_can_be_read(theme: str) -> None:
    style = (STYLES / f"{theme}.css").read_text("utf-8")
    colours = themes.read_colours(theme)
    page = mix(colours["page"], (0, 0, 0))
    # Paper with stripes and pages with a pattern have several colours.
    body = "".join(
        re.findall(r"^\s*body \{(.*?)\}", style, re.MULTILINE | re.DOTALL)
    )
    pages = [
        page,
        *(mix(sign, page) for sign in re.findall("#[0-9A-F]+", body)),
    ]
    weak: dict[str, float] = {}
    for name, colour in colours.items():
        if name in NO_TEXT or name.endswith("behind") or "card" in name:
            continue
        behind = colours.get(BACKGROUNDS.get(name, ""))
        for below in [mix(behind, page)] if behind else pages:
            weak[name] = min(
                weak.get(name, 21), contrast(mix(colour, below), below)
            )
    assert len(weak) > 15
    assert {n: ratio for n, ratio in weak.items() if ratio < ENOUGH} == {}


@pytest.mark.parametrize("theme", themes.THEMES)
def test_every_card_can_be_read(theme: str) -> None:
    style = (STYLES / f"{theme}.css").read_text("utf-8")
    colours = themes.read_colours(theme)
    page = mix(colours["page"], (0, 0, 0))
    cards = {
        name: dict(re.findall(r"--(card[a-z-]*): ([^;]+);", rule))
        for name, rule in re.findall(
            r"^\.([\w-]+) \{(.*?)\}", style, re.MULTILINE | re.DOTALL
        )
        if "--card:" in rule
    }
    names = [f"card-{name}" for name in models.CARDS]
    assert set(cards) in ({"first", "second"}, set(names))
    for card in cards.values():
        see_through = card["card"] == "transparent"
        below = page if see_through else mix(card["card"], page)
        text = card.get("card-text") or colours["card-text"]
        assert contrast(mix(text, below), below) >= ENOUGH
        # Big letters have a soft colour behind them.
        if soft := colours.get("card-behind"):
            assert contrast(mix(text, below), mix(soft, below)) >= ENOUGH


def test_every_theme_has_the_same_colours() -> None:
    names = {
        theme: {
            name
            for name in themes.read_colours(theme)
            if "behind" not in name and "card" not in name
        }
        for theme in themes.THEMES
    }
    # A colour that is see-through has no hex number.
    names["ascii"].add("found-back")
    assert len(set(map(frozenset, names.values()))) == 1


def test_the_night_fits_on_every_screen() -> None:
    night = scenes.draw_night()
    assert len(night.poses) == 12
    for pose in night.poses:
        lines = html.unescape(re.sub("<.*?>", "", pose)).split("\n")
        assert len(lines) == 13
        assert max(map(len, lines)) <= 36
        assert "".join(lines).count("o") == 1, "there is one eye"
    for grass in night.grass:
        assert [len(line) for line in grass.split("\n")] == [135] * 3
    assert all(stars.count("\n") == 10 for stars in night.stars)


def test_the_waves_have_no_seam() -> None:
    lines = scenes.draw_waves().split("\n")
    assert len(lines) == 7
    assert len(set(map(len, lines))) == 1
    heights = [
        sum(line[column] != " " for line in lines)
        for column in range(len(lines[0]))
    ]
    steps = zip(heights, [*heights[1:], heights[0]], strict=True)
    assert all(abs(one - other) <= 1 for one, other in steps)
    assert max(heights) == 7
