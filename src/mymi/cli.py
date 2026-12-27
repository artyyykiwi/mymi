"""The `mymi` command."""

import argparse
from collections.abc import Sequence
import contextlib
import datetime as dt
import functools
import os
import pathlib
import shlex
import socket
import sys
import types

import uvicorn

from mymi import errors
from mymi.blog import settings
from mymi.blog import starter
from mymi.web import app
from mymi.web import dev
from mymi.web import site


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

    post = commands.add_parser("post", help="start a post, as a draft")
    post.add_argument("title", help="the title of the post")
    post.add_argument(
        "--root",
        dest="folder",
        default=".",
        metavar="FOLDER",
        type=pathlib.Path,
        help="the folder of the blog (the current one)",
    )
    post.set_defaults(run=_post)

    dev_ = commands.add_parser(
        "dev", help="write, with drafts and pages that reload"
    )
    dev_.set_defaults(run=_dev)

    check = commands.add_parser("check", help="look for mistakes")
    check.set_defaults(run=_check)

    serve = commands.add_parser("serve", help="show a blog to visitors")
    serve.set_defaults(run=_serve)

    for command in (dev_, serve):
        command.add_argument("--host", help="where to listen (127.0.0.1)")
        command.add_argument("--port", help="the port to listen on (8000)")
    serve.add_argument("--workers", help="how many processes to start (1)")

    for command in (new, dev_, check, serve):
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
    print(f"write in it with: mymi dev {shlex.quote(str(options.folder))}")


def _post(options: argparse.Namespace) -> None:
    config = settings.load(options.folder, os.environ)
    now = dt.datetime.now(config.timezone)
    path = starter.add_post(options.folder, options.title, now)
    print(f"your post is in {path}")
    print("it is a draft. remove the line 'draft: true' to publish it")


def _check(options: argparse.Namespace) -> None:
    blog = site.read(options.folder, os.environ)
    print(blog.report())
    if blog.has_errors:
        raise SystemExit(1)


def _dev(options: argparse.Namespace) -> None:
    host, port = _find_address(options)
    tell = functools.partial(print, flush=True)
    workshop = dev.Workshop(options.folder, os.environ, tell)
    name = f"[{host}]" if ":" in host else host
    tell(f"write, save, and look at http://{name}:{port}")
    tell("press ctrl+c to stop")
    config = uvicorn.Config(
        app.create_preview(workshop),
        host=host,
        port=port,
        workers=1,
        log_level="warning",
    )
    with contextlib.suppress(KeyboardInterrupt):
        _WorkshopServer(config, workshop).run()


class _WorkshopServer(uvicorn.Server):
    """Doesn't wait for open pages, which listen for changes forever."""

    def __init__(self, config: uvicorn.Config, workshop: dev.Workshop) -> None:
        super().__init__(config)
        self._workshop = workshop

    def handle_exit(self, sig: int, frame: types.FrameType | None) -> None:
        self._workshop.close()
        super().handle_exit(sig, frame)


def _serve(options: argparse.Namespace) -> None:
    host, port = _find_address(options)
    workers = _number("--workers", options.workers, "WEB_CONCURRENCY", 1)
    blog = site.read(options.folder, os.environ)
    print(blog.report(), file=sys.stderr)
    if blog.has_errors:
        raise SystemExit(1)
    application = app.create_app(blog)
    if workers == 1:
        # Without the number, uvicorn would read WEB_CONCURRENCY itself,
        # and stop if it is empty.
        uvicorn.run(
            application,
            host=host,
            port=port,
            workers=1,
            server_header=False,
        )
        return
    # Every process reads the blog for itself. Reading it here first
    # shows mistakes once, before any of them starts.
    os.environ[app.ROOT_VARIABLE] = str(options.folder.resolve())
    uvicorn.run(
        "mymi.web.app:create_app",
        factory=True,
        host=host,
        port=port,
        workers=workers,
        server_header=False,
    )


def _find_address(options: argparse.Namespace) -> tuple[str, int]:
    """Returns where to listen, and explains it if that can't work."""
    host = options.host or os.environ.get("HOST") or "127.0.0.1"
    port = _number("--port", options.port, "PORT", 8000, highest=65535)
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
    return host, port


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
