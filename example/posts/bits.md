---
title: the number in my github bio
date: 2026-12-25
summary: two shifts and one or, step by step
tags: [bits]
art: bits
card: sage
---

My [GitHub bio](https://github.com/artyyykiwi) is one line of C, and it stands for one number. Click through it to see which
one:

```frames step alt="The line from the bio, worked out in five steps. The result is 2181038080"
1  [[((1U << ((5 * 7) - 4)) | (1U << ((6 * 5) - 5)))]]
2  ·
3  ·
4  ·
5  ·
> this is the line from the bio
---
1  ((1U << ((5 * 7) - 4)) | (1U << ((6 * 5) - 5)))
2  [[(1U << (35 - 4)) | (1U << (30 - 5))]]
3  ·
4  ·
5  ·
> 5 * 7 is 35, and 6 * 5 is 30
---
1  ((1U << ((5 * 7) - 4)) | (1U << ((6 * 5) - 5)))
2  (1U << (35 - 4)) | (1U << (30 - 5))
3  [[(1U << 31) | (1U << 25)]]
4  ·
5  ·
> 35 - 4 is 31, and 30 - 5 is 25
---
1  ((1U << ((5 * 7) - 4)) | (1U << ((6 * 5) - 5)))
2  (1U << (35 - 4)) | (1U << (30 - 5))
3  (1U << 31) | (1U << 25)
4  [[2147483648 | 33554432]]
5  ·
> each shift makes a power of two
---
1  ((1U << ((5 * 7) - 4)) | (1U << ((6 * 5) - 5)))
2  (1U << (35 - 4)) | (1U << (30 - 5))
3  (1U << 31) | (1U << 25)
4  2147483648 | 33554432
5  [[2181038080]]
> the or joins both numbers into one
```

## two shifts

`1U << 31` takes a single bit and moves it 31 places to the left. Every place doubles the number, so the result is
$2^{31}$. In the same way, `1U << 25` is $2^{25}$.

The `U` makes the 1 unsigned. Here it matters. The largest signed number with 32 bits is 2147483647, and $2^{31}$ is one more
than that.

## one or

The `|` in the middle is an "or". It keeps every bit that is set on at least one side. These two numbers have no bit in
common, so here it gives the same result as a plus:

$$
2^{31} + 2^{25} = 2181038080
$$

In decimal, that looks like any other number. In binary, you can see both bits, counted from 0 on the right:

```ascii alt="The number in binary, in groups of four digits, with the hex digits below. Only bit 31 and bit 25 are set"
bit 31 bit 25
│      │
[[1000 0010]] 0000 0000 0000 0000 0000 0000
8    2    0    0    0    0    0    0
```

Four bits make one hex digit, so the same number is `0x82000000`.

## try it

Python needs no `U`, because its whole numbers can be as large as you like.

```python title="bio.py"
bio = (1 << ((5 * 7) - 4)) | (1 << ((6 * 5) - 5))

print(bio)
print(hex(bio))
print(f"{bio:032b}")
```

It prints the number in three ways:

```text
2181038080
0x82000000
10000010000000000000000000000000
```

## bits as switches

One number can hold many small yes or no answers, one in each bit. Discord does this with intents, which say what kinds of
events a bot wants to get. For example, `1 << 0` asks for changes to servers, `1 << 9` asks for messages in servers, and `|`
joins them:

```python
wanted = (1 << 0) | (1 << 9)

print(wanted)  # 513
```
