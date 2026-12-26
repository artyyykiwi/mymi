"""The `mymi` command."""

import argparse
from collections.abc import Sequence
import os
import pathlib
import shlex
import socket
import sys

import uvicorn

from mymi import app
from mymi import errors
from mymi import settings
from mymi import starter


def main(arguments: Sequence[str] | None = None) -> int:
    """Runs the command, and returns its exit code.

    Args:
        arguments: What comes after `mymi`. Without it, the arguments of
            this process.
    """
    options = _parser().parse_args(arguments)
    try:
        options.run(options)
    except errors.BlogError as error:
        print(f"mymi: {error}", file=sys.stderr)
        return 1
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mymi",
        description=(
            "a simple way to create a blog. write in markdown, pick a theme."
        ),
    )
    commands = parser.add_subparsers(
        title="commands", metavar="COMMAND", required=True
    )

    new = commands.add_parser("new", help="start a blog in a folder")
    new.set_defaults(run=_new)

    serve = commands.add_parser("serve", help="show a blog to visitors")
    serve.add_argument("--host", help="where to listen (127.0.0.1)")
    serve.add_argument("--port", help="the port to listen on (8000)")
    serve.add_argument("--workers", help="how many processes to start (1)")
    serve.set_defaults(run=_serve)

    for command in (new, serve):
        command.add_argument(
            "folder",
            nargs="?",
            default=".",
            type=pathlib.Path,
            help="the folder of the blog (the current one)",
        )
    return parser


def _new(options: argparse.Namespace) -> None:
    starter.create(options.folder)
    print(f"your blog is in {options.folder}")
    print(f"start it with: mymi serve {shlex.quote(str(options.folder))}")


def _serve(options: argparse.Namespace) -> None:
    host = options.host or os.environ.get("HOST") or "127.0.0.1"
    port = _number("--port", options.port, "PORT", 8000, highest=65535)
    workers = _number("--workers", options.workers, "WEB_CONCURRENCY", 1)
    # Every process reads the blog for itself. Reading it here first
    # turns a mistake into one line, before any of them starts.
    settings.load(options.folder, os.environ)
    _try_address(host, port)
    os.environ[app.ROOT_VARIABLE] = str(options.folder.resolve())
    uvicorn.run(
        "mymi.app:create_app",
        factory=True,
        host=host,
        port=port,
        workers=workers,
    )


def _try_address(host: str, port: int) -> None:
    """Makes sure that mymi can listen here, or explains why not."""
    try:
        family, *_, address = socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM
        )[0]
        socket.create_server(address, family=family).close()
    except (socket.gaierror, UnicodeError):
        raise errors.BlogError(
            f"there is no address called {host!r}. The host has to be an "
            "address of this computer, such as 127.0.0.1"
        ) from None
    except OSError as error:
        reason = os.strerror(error.errno or 0).lower()
        raise errors.BlogError(
            f"can't listen on {host}, port {port}: {reason}. Choose another "
            "address with --host or --port"
        ) from error


def _number(
    option: str,
    given: str | None,
    variable: str,
    default: int,
    highest: int | None = None,
) -> int:
    """Takes a number from the option, the variable or the default."""
    name, text = option, given
    if text is None:
        name, text = variable, os.environ.get(variable) or str(default)
    number = int(text) if text.isascii() and text.isdigit() else 0
    if number < 1 or (highest is not None and number > highest):
        limits = f"from 1 to {highest}" if highest else "1 or more"
        raise errors.BlogError(
            f"{name} has to be a whole number, {limits}, not {text!r}"
        )
    return number
