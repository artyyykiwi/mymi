---
title: a whole discord bot in one file
date: 2026-12-26 09:00
summary: one command, one answer, one python file
tags: [phobos, python]
art: ping pong
card: mustard
---

This is a complete Discord bot. Somebody writes `/ping`, and the bot answers `Pong!`. It is made with
[Phobos](https://github.com/artyyykiwi/phobos), the framework that I am building.

```python title="bot.py"
import os

from phobos import bot
from phobos import interactions

app = bot.Bot(os.environ["DISCORD_TOKEN"])


@app.command()
async def ping(context: interactions.Context) -> None:
    """Check that the bot is awake."""
    await context.respond("Pong!")


app.run()
```

Every part of it has one job:

| part | what it does |
| --- | --- |
| `bot.Bot(...)` | puts everything together, but does not connect yet |
| `@app.command()` | makes `/ping` out of the function. The name and the description come from the function too |
| `context.respond(...)` | answers the person who asked[^1] |
| `app.run()` | connects, tells Discord about the command, and runs until you press Ctrl+C |

> [!NOTE]
> Phobos is still being written, so names can change. Its tests use a fake Discord server. Nobody has tried it with the
> real Discord yet.

This is what happens when somebody uses the command:

```frames fps=4 play="send /ping" alt="A message with /ping goes from you to the bot, and Pong! comes back"
┌─────┐                         ┌─────┐
│ you │[[ /ping ]]··················│ bot │
└─────┘                         └─────┘
> /ping is on its way
---
┌─────┐                         ┌─────┐
│ you │······[[ /ping ]]············│ bot │
└─────┘                         └─────┘
> /ping is on its way
---
┌─────┐                         ┌─────┐
│ you │············[[ /ping ]]······│ bot │
└─────┘                         └─────┘
> /ping is on its way
---
┌─────┐                         ┌─────┐
│ you │··················[[ /ping ]]│ bot │
└─────┘                         └─────┘
> /ping is on its way
---
┌─────┐                         ┌─────┐
│ you │·························│[[ bot ]]│
└─────┘                         └─────┘
> the bot runs ping()
---
┌─────┐                         ┌─────┐
│ you │·························│[[ bot ]]│
└─────┘                         └─────┘
> the bot runs ping()
---
┌─────┐                         ┌─────┐
│ you │··················[[ Pong! ]]│ bot │
└─────┘                         └─────┘
> the answer is on its way
---
┌─────┐                         ┌─────┐
│ you │············[[ Pong! ]]······│ bot │
└─────┘                         └─────┘
> the answer is on its way
---
┌─────┐                         ┌─────┐
│ you │······[[ Pong! ]]············│ bot │
└─────┘                         └─────┘
> the answer is on its way
---
┌─────┐                         ┌─────┐
│ you │[[ Pong! ]]··················│ bot │
└─────┘                         └─────┘
> the bot said Pong!
```

## the trip

Discord sits in the middle of every step. This is a mermaid diagram that the blog turned into text, so you can select it,
search it and copy it.

```mermaid alt="You send /ping to Discord. Discord sends InteractionCreate to the bot. The bot responds with Pong!, and Discord shows it to you"
sequenceDiagram
  you->>discord: /ping
  discord->>bot: InteractionCreate
  bot->>discord: respond("Pong!")
  discord->>you: Pong!
```

`InteractionCreate` is the event that tells the bot about the command. Phobos looks up the function that belongs to it, and
calls it.

## when one connection is not enough

Discord lets one connection carry up to 2,500 servers. A bigger bot opens several, called shards, and every server belongs
to exactly one of them. With $n$ shards, this picks which:

$$
\text{shard} = \left\lfloor \frac{\text{server id}}{2^{22}} \right\rfloor \bmod n
$$

In Python, that is `(server_id >> 22) % n`. With 16 shards, a server with the ID 175928847299117063 belongs to shard 4.

You don't have to work this out yourself. Phobos has a `ShardedGateway` that opens all the connections and makes them look
like one.

[^1]: Discord waits three seconds for the first answer. If your function needs longer than two, Phobos asks for more time,
    and the person sees that the bot is thinking.
