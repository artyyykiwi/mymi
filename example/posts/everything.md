---
title: everything a post can do
date: 2026-12-21
updated: 2026-12-26
summary: a page to copy from when you forget how something is written
tags: [mymi]
art: hello
---

This page shows what the text of a post can hold. To see how something is written, add `.md` to the address of this page
and copy what you need.

## text

Every heading with `##` starts a new topic, with links to the ones next to it.

A sentence can have **bold** words, *italic* words, `code` and ~~a mistake~~. It can also have a footnote.[^1]

> Every line of a quote starts with `>`.

### lists

A normal list has no order:

- posts are in `posts/`
- pictures are in `static/`

A list with numbers has one:

1. Write a post.
2. Look for mistakes with `mymi check`.
3. Show it to people with `mymi serve`.

A task list shows what is done:

- [x] write this page
- [ ] replace it with a real post

### words and what they mean

front matter
: the settings between the two `---` lines at the top of a post

draft
: a post that only `mymi dev` shows

### a table

| shift | number | hex |
| --- | ---: | ---: |
| `1 << 0` | 1 | `0x1` |
| `1 << 4` | 16 | `0x10` |
| `1 << 8` | 256 | `0x100` |

## links and pictures

A link can go to [another post](bits.md), to [a part of another post](ping.md#the-trip) or to
[another site](https://github.com/artyyykiwi).

This picture is the file `static/bits.png`:

![Two rows of 16 small squares. The first and the seventh square of the upper row are green, all others are empty.](bits.png)

It shows the number from [my GitHub bio](bits.md#one-or). Every square is one bit, and the green ones are set.

## notes

> [!NOTE]
> The address of a post is the name of its file. `posts/ping.md` is shown at `/ping`.

> [!TIP]
> `MYMI_THEME=kiwi mymi dev example` shows the blog in the folder `example` in another theme, and changes no file.

> [!IMPORTANT]
> Every post needs a `title` and a `date`. Everything else can be left out.

> [!WARNING]
> A post with a date in the future stays hidden until that time comes.

> [!CAUTION] read this before you allow html
> With `raw_html = true`, posts can contain HTML. Only turn it on if you trust everybody who writes posts.

## code

Code has colours, a title and a button to copy it:

```python title="squares.py"
number = 0x82000000

for shift in (16, 0):
    row = number >> shift & 0xFFFF
    print(f"{row:016b}".replace("0", ".").replace("1", "#"))
```

This one draws the picture from above with text:

```text
#.....#.........
................
```

## maths

A formula can stand in a sentence, such as $e^{i\pi} + 1 = 0$. A longer one gets its own line:

$$
\sum_{k=1}^{n} k = \frac{n(n+1)}{2}
$$

With `align`, several lines have their equals signs below each other, and every line has a number:

\begin{align}
(a + b)^2 &= (a + b)(a + b) \\
&= a^2 + 2ab + b^2
\end{align}

Money stays money. If something costs $5 or $10, that is not a formula.

## drawings

### a mermaid diagram

The server turns the diagram into text:

```mermaid alt="A Markdown file is checked, becomes HTML, and then you see it"
graph LR
  A[markdown] --> B[check] --> C[html] --> D[you]
```

### a picture made of text

Words get a colour by themselves, and two square brackets on each side mark the part that matters. This is the plan of a
post on a wide screen:

```ascii alt="The plan of a post. The date and the title are at the top, the headings are on the left, and the text is on the right" caption="Fig 1. The plan of a post."
┌──────────────────────────────────────────┐
│ date                                     │
│ title                                    │
│                                          │
│ ┌──────────┐  ┌────────────────────────┐ │
│ │ headings │  │ [[text]]                   │ │
│ │          │  │                        │ │
│ │          │  │                        │ │
│ └──────────┘  └────────────────────────┘ │
└──────────────────────────────────────────┘
```

### an animation

This one plays from start to end. It counts to seven with three bits:

```frames fps=2 play="count to seven" alt="Three bits count from 0 to 7. At the end all of them are set, and 4 + 2 + 1 is 7"
┌───────────┐
│ 0   0   0 │ = [[0]]
└───────────┘
  4   2   1
> 000 is 0
---
┌───────────┐
│ 0   0   1 │ = [[1]]
└───────────┘
  4   2   1
> 001 is 1
---
┌───────────┐
│ 0   1   0 │ = [[2]]
└───────────┘
  4   2   1
> 010 is 2
---
┌───────────┐
│ 0   1   1 │ = [[3]]
└───────────┘
  4   2   1
> 011 is 3
---
┌───────────┐
│ 1   0   0 │ = [[4]]
└───────────┘
  4   2   1
> 100 is 4
---
┌───────────┐
│ 1   0   1 │ = [[5]]
└───────────┘
  4   2   1
> 101 is 5
---
┌───────────┐
│ 1   1   0 │ = [[6]]
└───────────┘
  4   2   1
> 110 is 6
---
┌───────────┐
│ 1   1   1 │ = [[7]]
└───────────┘
  4   2   1
> 111 is 7
```

### an animation with steps

Here you decide when it goes on. It sorts three numbers:

```frames step alt="The numbers 3, 1 and 2 are sorted. After two swaps they are 1, 2 and 3"
[[3   1]]   2
> 3 is bigger than 1, so they swap
---
1   [[3   2]]
> 3 is bigger than 2, so they swap
---
[[1   2]]   3
> 1 is smaller than 2, so they stay
---
[[1   2   3]]
> everything is in order
```

[^1]: It goes to the bottom of the page.
