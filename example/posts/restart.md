---
title: buttons that still work after a restart
date: 2026-12-20
summary: the data lives inside the message
tags: [phobos]
art: buttons
draft: true
---

A bot sends a message with a button, and then it restarts. An hour later, someone clicks the button. How does the bot know
what it was about?

```frames step alt="A message with a button stays while the bot restarts. A click brings the data in the message back to the bot"
┌────────────────────┐                    ┌───────┐
│ A new ticket.      │····················│  bot  │
│ ( Close )          │                    └───────┘
│ opened_by = 42     │
└────────────────────┘
> the bot has sent a message with a button
---
┌────────────────────┐                    ┌───────┐
│ A new ticket.      │                    │[[  off  ]]│
│ ( Close )          │                    └───────┘
│ opened_by = 42     │
└────────────────────┘
> the bot stops, but the message stays
---
┌────────────────────┐                    ┌───────┐
│ A new ticket.      │····················│[[  bot  ]]│
│ ( Close )          │                    └───────┘
│ opened_by = 42     │
└────────────────────┘
> the bot is back, and remembers nothing
---
┌────────────────────┐                    ┌───────┐
│ A new ticket.      │····················│  bot  │
│ [[( Close )]]          │                    └───────┘
│ opened_by = 42     │
└────────────────────┘
> someone clicks the old button
---
┌────────────────────┐                    ┌───────┐
│ A new ticket.      │··[[ opened_by = 42 ]]··│  bot  │
│ ( Close )          │                    └───────┘
│ opened_by = 42     │
└────────────────────┘
> the click brings the data back
```

## a ticket with a button

```python title="tickets.py"
import os

from phobos import bot
from phobos import errors
from phobos import interactions
from phobos import layouts
from phobos import models

app = bot.Bot(os.environ["DISCORD_TOKEN"])


class Ticket(models.Model, frozen=True, kw_only=True):
    """What the button has to remember."""

    opened_by: models.Snowflake


@app.button("close", "Close", Ticket)
async def close(context: interactions.Context, state: Ticket) -> None:
    """Closes the ticket, but only for the person who opened it."""
    if context.user.id != state.opened_by:
        raise errors.CheckFailedError("This is not your ticket.")
    await context.update("This ticket is closed.")


@app.command()
async def ticket(context: interactions.Context) -> None:
    """Open a ticket."""
    button = close.build(Ticket(opened_by=context.user.id))
    await context.respond("A new ticket.", components=[layouts.row(button)])


app.run()
```

There is no database and no list of open tickets.

## where the data is

A button like this one has a `custom_id`, a short text that comes back with each click. Phobos writes the name of the button
into it, then a `~`, then the data. With the ID 175928847299117063, it looks like this:

```text
close~3pf3epHPAnEGWsECAAc
```

After a restart, `close` is still the name of the same function, and the rest is still the same `Ticket`.

> [!IMPORTANT]
> Everybody who sees the message can use the button and read its data. So compare the person with the data, as `close` does,
> and keep secrets out of it.

## the limits

- A `custom_id` has at most 100 characters. For more data, store it yourself and put only its ID into the button.
- If you rename the button, the old ones stop working.
- You can add a field with a default later. If you rename or remove one, people read that the button is out of date.
