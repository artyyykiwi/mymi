---
title: why my bot can't ping everyone by accident
date: 2026-12-22
summary: a repeated message never pings the whole server
tags: [phobos, safety]
art: safe
---

Many bots repeat what people write. That can go wrong. If the bot is allowed to ping everyone, a person who is not allowed to
do that can let the bot do it for them.

```frames fps=1 play="send !echo" alt="Someone writes !echo @everyone. The bot repeats the word, but only the person who asked may be pinged"
┌─────┐                 ┌─────┐                 ┌─────────┐
│ you │[[ !echo @everyone ]]│ bot │·················│ channel │
└─────┘                 └─────┘                 └─────────┘
may be pinged: ?
> someone tries it
---
┌─────┐                 ┌─────┐                 ┌─────────┐
│ you │·················│[[ bot ]]│·················│ channel │
└─────┘                 └─────┘                 └─────────┘
may be pinged: ?
> the bot repeats the text
---
┌─────┐                 ┌─────┐                 ┌─────────┐
│ you │·················│ bot │·················│ channel │
└─────┘                 └─────┘                 └─────────┘
may be pinged: [[only you]]
> phobos adds who may be pinged
---
┌─────┐                 ┌─────┐                 ┌─────────┐
│ you │·················│ bot │[[ @everyone ]]······│ channel │
└─────┘                 └─────┘                 └─────────┘
may be pinged: only you
> the answer is on its way
---
┌─────┐                 ┌─────┐                 ┌─────────┐
│ you │·················│ bot │······[[ @everyone ]]│ channel │
└─────┘                 └─────┘                 └─────────┘
may be pinged: only you
> the word arrives, but the ping does not
```

## the bot

This bot repeats everything after `!echo`. Nothing in it is about pings.

```python title="echo.py"
import os

from phobos import bot
from phobos import intents
from phobos import interactions

app = bot.Bot(
    os.environ["DISCORD_TOKEN"],
    prefix="!",
    intents=intents.UNPRIVILEGED | intents.Intents.MESSAGE_CONTENT,
)


@app.command()
async def echo(context: interactions.Context, text: str) -> None:
    """Repeat a text.

    Args:
        context: Where to answer.
        text: What to repeat
    """
    await context.respond(text)


app.run()
```

## what goes to discord

Discord lets a bot say who may be pinged, in a field called `allowed_mentions`. If a normal message comes without it, Discord
pings everyone it can. So [Phobos](https://github.com/artyyykiwi/phobos) always fills it in. After
`!echo @everyone free cake`, these two fields are in the answer:

```json
{
  "content": "@everyone free cake",
  "allowed_mentions": {
    "parse": [],
    "users": ["175928847299117063"]
  }
}
```

`parse` lists what Discord should look for in the text. Here that is nothing. `users` holds one ID, the person who asked. The
word `@everyone` is still there to read, but nobody else gets a ping.

An answer to a slash command, or a message from `app.rest.send_message`, can also ping people whose names are in the text. It
never pings a role or the whole server.

## if you mean it

Sometimes everyone should know. Then say so:

```python
await context.respond(
    layouts.Message(
        content="@everyone the game starts in five minutes",
        mentions=layouts.Mentions(everyone=True),
    )
)
```

`layouts` comes from `phobos` too. For roles, write `layouts.Mentions(roles=[...])` with their IDs.

> [!WARNING]
> `app.rest.request(...)` is for calls that Phobos does not know. It sends your data exactly as you wrote it, so there you
> have to fill in `allowed_mentions` yourself.
