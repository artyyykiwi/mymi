---
title: two ways to write the same command
date: 2026-12-23
summary: a function or a class, discord sees no difference
tags: [python, phobos]
art: two ways
---

In [Phobos](https://github.com/artyyykiwi/phobos), a command can be a function or a class. This one rolls a die, once in each
style. You can choose the one that you like to read.

```ascii alt="A function and a class both lead to the same command, /roll"
┌────────────────┐    ┌────────────────┐
│   a function   │    │    a class     │
└────────────────┘    └────────────────┘
        │                      │
┌──────────────────────────────────────┐
│                [[/roll]]                 │
└──────────────────────────────────────┘
```

## a function

```python title="roll.py"
import random
from typing import Annotated

from phobos import commands
from phobos import interactions


@commands.command()
async def roll(
    context: interactions.Context,
    sides: Annotated[int, commands.integer("How many", min_value=1)] = 6,
) -> None:
    """Roll a die."""
    await context.respond(f"You rolled {random.randint(1, sides)}.")
```

The name of the command is the name of the function. The description is the first line of the docstring, without
the full stop. The option is a parameter, and it has a default, so people can leave it out.

## a class

This goes into the same file:

```python
class Roll(commands.Command):
    name = "roll"
    description = "Roll a die"
    sides = commands.integer("How many", min_value=1, default=6)

    async def run(self, context: interactions.Context) -> None:
        await context.respond(f"You rolled {random.randint(1, self.sides)}.")
```

Here everything has a name of its own. The option is an attribute, and `self.sides` is what the person entered.

## what discord sees

Before a command goes to Discord, Phobos turns it into plain data. You can compare the two:

```python
print(roll.to_model() == Roll().to_model())  # True
```

Both end up as this JSON:

```json
{
  "type": 1,
  "name": "roll",
  "description": "Roll a die",
  "options": [
    {
      "type": 4,
      "name": "sides",
      "description": "How many",
      "min_value": 1
    }
  ]
}
```

The 4 stands for a whole number. The default is not in there, because it never leaves your bot.

## which one to take

- A function has less to name. Its own name, docstring and parameters say almost everything.
- A class can inherit. Commands that extend `Roll` have the option `sides` too.

Add one of them to a bot with `app.add(roll)` or `app.add(Roll())`. Not both, because two commands can't share a name. How
the rest of a bot looks is in [a whole discord bot in one file](ping.md).
