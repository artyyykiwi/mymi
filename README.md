![mymi, by artykiwi: a simple way to create a blog. write in markdown, pick a theme. Next to it stands a kiwi in front of a full moon.](https://raw.githubusercontent.com/artyyykiwi/mymi/main/assets/banner.png)

A blog is a folder: one file with settings, one Markdown file for every
post, and your pictures. mymi turns that folder into a website. There is
no database to look after, and nothing is loaded from other sites.

## Start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/),
which brings the right Python with it.

```
uv tool install mymi-blog
mymi new my-blog
mymi dev my-blog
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

## Write a post

A post is a file in `my-blog/posts`, and its name is the address.
`posts/hello-bits.md` is shown at `/hello-bits`:

````
---
title: hello bits
date: 2026-12-26
summary: what a shift does to a number
tags: [bits]
---

Shifting a number by $n$ bits multiplies it by $2^n$.

```python
print(1 << 4)
```

```mermaid
graph LR
    A[1] --> B[2] --> C[4]
```
````

- Code, formulas and diagrams are finished on the server. The diagram
  becomes text that everybody can select and copy.
- `draft: true` hides a post from visitors, and so does a date in the
  future.
- A mistake in a post is an error with a file and a line, before anybody
  sees it.

[everything.md](https://github.com/artyyykiwi/mymi/blob/main/example/posts/everything.md) shows all that a post can
do. To see it, get the repository and run `mymi dev example`.

## Pick a theme

There are five. You choose one in `mymi.toml`, and every post works in all
of them:

```toml
theme = "kiwi"
```

Visitors can't change it, and only the chosen theme is sent to them.

<table>
  <tr>
    <td><img src="https://raw.githubusercontent.com/artyyykiwi/mymi/main/assets/kiwi.jpg" alt="The kiwi theme: a kiwi made of characters walks through grass at night"></td>
    <td><img src="https://raw.githubusercontent.com/artyyykiwi/mymi/main/assets/simple.jpg" alt="The simple theme: black text on white in one column"></td>
  </tr>
  <tr>
    <td align="center"><code>kiwi</code></td>
    <td align="center"><code>simple</code></td>
  </tr>
  <tr>
    <td><img src="https://raw.githubusercontent.com/artyyykiwi/mymi/main/assets/printout.jpg" alt="The printout theme: green striped printer paper with holes at the sides"></td>
    <td><img src="https://raw.githubusercontent.com/artyyykiwi/mymi/main/assets/bitmap.jpg" alt="The bitmap theme: windows and pixel letters in two colours"></td>
  </tr>
  <tr>
    <td align="center"><code>printout</code></td>
    <td align="center"><code>bitmap</code></td>
  </tr>
  <tr>
    <td><img src="https://raw.githubusercontent.com/artyyykiwi/mymi/main/assets/ascii.jpg" alt="The ascii theme: big green letters made of characters on black"></td>
    <td><img src="https://raw.githubusercontent.com/artyyykiwi/mymi/main/assets/post.jpg" alt="A post with an animation, a diagram and a formula"></td>
  </tr>
  <tr>
    <td align="center"><code>ascii</code></td>
    <td align="center">a post</td>
  </tr>
</table>

## Count your visitors

With this line in `mymi.toml`, the bottom of every page says "you are
visitor number: 42":

```toml
visitors = true
```

It is off by default, because it sets a cookie. The cookie holds only that
number. mymi keeps the last number in the file `visitors.sqlite3`, in the
folder of the blog or in the one that the variable `MYMI_STATE` names. The
two ways below take care of that.

## Put it online

Write the real address into `mymi.toml`, such as
`url = "https://blog.example.com"`, and look for mistakes with
`mymi check my-blog`. Then there are two ways. Both listen on port 8000 of
the server itself, and need a web server in front that does HTTPS. With
[Caddy](https://caddyserver.com), the few lines in
[deploy/Caddyfile](https://github.com/artyyykiwi/mymi/blob/main/deploy/Caddyfile) are enough.

**With Docker.** The blog is attached from outside, and nothing in the
container can be written to, except for the number of visitors.

```
git clone https://github.com/artyyykiwi/mymi.git
cd mymi
BLOG=/path/to/my-blog docker compose up --build --detach
```

**With systemd.** The blog is in `/srv/blog`, and these commands need
root:

```
git clone https://github.com/artyyykiwi/mymi.git /opt/mymi
cd /opt/mymi
UV_PYTHON_INSTALL_DIR=/opt/python uv sync --locked --no-dev
cp deploy/mymi.service /etc/systemd/system/
systemctl enable --now mymi
```

To publish a post, copy it to the server and restart. A post with a date
in the future appears by itself. `/health` says "ok" for programs that
watch the blog.

## Work on mymi

```
git clone https://github.com/artyyykiwi/mymi.git
cd mymi
uv run mymi dev example
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest
```

## License

[MIT](https://github.com/artyyykiwi/mymi/blob/main/LICENSE).
The fonts, htmx, Alpine.js and KaTeX come with licenses of their own, which
are next to them.
