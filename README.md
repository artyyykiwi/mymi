![mymi, by artykiwi: a simple way to create a blog. write in markdown, pick a theme. Next to it stands a kiwi in front of a full moon.](assets/banner.png)

A blog is a folder: one file with settings, one Markdown file for every
post, and your pictures. mymi turns that folder into a website. There is
no database, and nothing is loaded from other sites.

> [!NOTE]
> mymi is being built right now. Writing posts works, and the
> `ascii` theme is done. Search, a feed and the other themes are next.

## Start

You need [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run mymi new my-blog
uv run mymi dev my-blog
```

Then open <http://127.0.0.1:8000>, and change a file in `my-blog`. The
page reloads by itself.

| command | what it does |
| --- | --- |
| `mymi new FOLDER` | starts a blog |
| `mymi post "TITLE" --root FOLDER` | starts a post, as a draft |
| `mymi dev FOLDER` | for writing, with drafts and live reload |
| `mymi check FOLDER` | looks for mistakes |
| `mymi serve FOLDER` | for visitors |

## Pick a theme

There are five. You choose one in `mymi.toml`, and every post works in all
of them:

```toml
theme = "kiwi"
```

The pictures show where this is going. Today a theme sets the colours.

<table>
  <tr>
    <td><img src="assets/kiwi.jpg" alt="The kiwi theme: a kiwi made of characters walks through grass at night"></td>
    <td><img src="assets/simple.jpg" alt="The simple theme: black text on white in one column"></td>
  </tr>
  <tr>
    <td align="center"><code>kiwi</code></td>
    <td align="center"><code>simple</code></td>
  </tr>
  <tr>
    <td><img src="assets/printout.jpg" alt="The printout theme: green striped printer paper with holes at the sides"></td>
    <td><img src="assets/bitmap.jpg" alt="The bitmap theme: windows and pixel letters in two colours"></td>
  </tr>
  <tr>
    <td align="center"><code>printout</code></td>
    <td align="center"><code>bitmap</code></td>
  </tr>
  <tr>
    <td><img src="assets/ascii.jpg" alt="The ascii theme: big green letters made of characters on black"></td>
    <td><img src="assets/post.jpg" alt="A post with an animation, a diagram and a formula"></td>
  </tr>
  <tr>
    <td align="center"><code>ascii</code></td>
    <td align="center">a post</td>
  </tr>
</table>

## Work on mymi

```
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest
```

## License

[MIT](LICENSE)
