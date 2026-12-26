"""Tests for the `mymi` command."""

from collections.abc import Iterator
import contextlib
import os
import pathlib
import signal
import socket
import subprocess
import sys
import time

import httpx
import pytest

from mymi import cli
from mymi import settings


def files(root: pathlib.Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
    }


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as server:
        port: int = server.getsockname()[1]
    return port


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Replaces the server. Returns the options it was started with."""
    options: dict[str, object] = {}

    def run(_: str, **given: object) -> None:
        options.update(given)

    def create_server(*_: object, **__: object) -> socket.socket:
        return socket.socket()

    monkeypatch.setattr("uvicorn.run", run)
    monkeypatch.setattr("socket.create_server", create_server)
    return options


@contextlib.contextmanager
def serving(
    root: pathlib.Path, *options: str
) -> Iterator[tuple[subprocess.Popen[bytes], str]]:
    """Runs `mymi serve` as its own process, until it answers."""
    port = free_port()
    command = [sys.executable, "-m", "mymi", "serve", str(root)]
    process = subprocess.Popen([*command, "--port", str(port), *options])
    address = f"http://127.0.0.1:{port}/"
    try:
        for _ in range(100):
            with contextlib.suppress(httpx.TransportError):
                httpx.get(address)
                break
            assert process.poll() is None, "mymi serve stopped by itself"
            time.sleep(0.1)
        yield process, address
    finally:
        # Not kill, because that would leave the workers running.
        process.terminate()
        process.wait(timeout=10)


def test_new_makes_a_blog_that_can_be_read(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "some/blog"
    assert cli.main(["new", str(root)]) == 0
    assert files(root) == {"mymi.toml", "posts/hello.md"}
    assert (root / "static").is_dir()
    assert settings.load(root, {}).title == "my blog"
    assert f"mymi serve {root}" in capsys.readouterr().out


def test_new_uses_the_current_folder(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.main(["new"]) == 0
    assert "mymi.toml" in files(tmp_path)


def test_new_never_overwrites_a_blog(
    blog: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (blog / "mymi.toml").write_text('title = "mine"', "utf-8")
    assert cli.main(["new", str(blog)]) == 1
    assert (blog / "mymi.toml").read_text("utf-8") == 'title = "mine"'
    assert "there is already a blog in" in capsys.readouterr().err


def test_new_keeps_posts_that_are_already_there(
    tmp_path: pathlib.Path,
) -> None:
    (tmp_path / "posts").mkdir()
    (tmp_path / "posts/mine.md").write_text("mine", "utf-8")
    assert cli.main(["new", str(tmp_path)]) == 0
    assert files(tmp_path) == {"mymi.toml", "posts/mine.md"}
    assert (tmp_path / "posts/mine.md").read_text("utf-8") == "mine"


def test_the_suggested_commands_can_be_copied(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.main(["serve", "my blog"]) == 1
    assert capsys.readouterr().err.endswith("mymi new 'my blog'\n")
    assert cli.main(["new", "my blog"]) == 0
    assert capsys.readouterr().out.endswith("mymi serve 'my blog'\n")


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
def test_new_explains_a_folder_without_permission(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "locked").mkdir(mode=0o000)
    assert cli.main(["new", str(tmp_path / "locked")]) == 1
    message = capsys.readouterr().err
    assert message.startswith("mymi: can't write ")
    assert message.endswith("Permission denied\n")


def test_new_explains_a_folder_that_is_a_file(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "file").touch()
    assert cli.main(["new", str(tmp_path / "file")]) == 1
    assert capsys.readouterr().err.startswith("mymi: can't write ")


def test_a_mistake_is_one_line_without_a_traceback(
    blog: pathlib.Path,
) -> None:
    (blog / "mymi.toml").write_text('theme = "kiwii"', "utf-8")
    # With several workers, each of them would show its own traceback.
    command = [sys.executable, "-m", "mymi", "serve", "--workers", "2"]
    done = subprocess.run(
        [*command, str(blog)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert done.returncode == 1
    assert done.stdout == ""
    assert done.stderr == (
        "mymi: mymi.toml: there is no theme called 'kiwii'. "
        "Did you mean 'kiwi'?\n"
    )


@pytest.mark.parametrize("workers", ["1", "2"])
def test_serve_shows_the_blog_and_stops_with_ctrl_c(
    blog: pathlib.Path, workers: str
) -> None:
    with serving(blog, "--workers", workers) as (process, address):
        assert ">my blog</h1>" in httpx.get(address).text
        process.send_signal(signal.SIGINT)
        process.wait(timeout=10)


@pytest.mark.usefixtures("started")
@pytest.mark.parametrize(
    ("given", "message"),
    [
        ("--port=http", "--port has to be a whole number, from 1 to 65535"),
        ("--port=70000", "from 1 to 65535, not '70000'"),
        ("PORT=-1", "PORT has to be a whole number, from 1 to 65535"),
        ("--workers=0", "--workers has to be a whole number, 1 or more"),
        ("WEB_CONCURRENCY=two", "WEB_CONCURRENCY has to be a whole number"),
    ],
)
def test_wrong_numbers_are_explained(
    blog: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    given: str,
    message: str,
) -> None:
    name, value = given.split("=")
    arguments = [given] if name.startswith("--") else []
    if not arguments:
        monkeypatch.setenv(name, value)
    assert cli.main(["serve", str(blog), *arguments]) == 1
    assert message in capsys.readouterr().err


def test_serve_listens_on_this_computer_only(
    blog: pathlib.Path, started: dict[str, object]
) -> None:
    assert cli.main(["serve", str(blog)]) == 0
    assert started == {"host": "127.0.0.1", "port": 8000, "workers": 1}


def test_options_win_over_variables(
    blog: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    started: dict[str, object],
) -> None:
    monkeypatch.setenv("HOST", "127.0.0.2")
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("WEB_CONCURRENCY", "3")
    assert cli.main(["serve", str(blog)]) == 0
    variables = {"host": "127.0.0.2", "port": 9000, "workers": 3}
    assert started == {"factory": True, **variables}

    arguments = ["--host", "127.0.0.3", "--port", "9001", "--workers", "4"]
    assert cli.main(["serve", str(blog), *arguments]) == 0
    options = {"host": "127.0.0.3", "port": 9001, "workers": 4}
    assert started == {"factory": True, **options}


def test_a_taken_port_is_explained(
    blog: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        assert cli.main(["serve", str(blog), "--port", str(port)]) == 1
    assert capsys.readouterr().err == (
        f"mymi: can't listen on 127.0.0.1, port {port}: address already in "
        "use. Choose another address with --host or --port\n"
    )


@pytest.mark.parametrize("host", ["http://127.0.0.1", "blog..example"])
def test_a_wrong_host_is_explained(
    blog: pathlib.Path, capsys: pytest.CaptureFixture[str], host: str
) -> None:
    assert cli.main(["serve", str(blog), "--host", host]) == 1
    message = capsys.readouterr().err
    assert message.startswith(f"mymi: there is no address called {host!r}.")


def test_the_program_ends_after_using_latex(blog: pathlib.Path) -> None:
    text = "---\ntitle: a\ndate: 2026-12-25\n---\n$x$"
    (blog / "posts/maths.md").write_text(text, "utf-8")
    code = (
        "import pathlib, sys; from mymi import site;"
        "blog = site.read(pathlib.Path(sys.argv[1]), {});"
        "print(blog.post('maths').count('katex-html'))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(blog)],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    assert done.stdout == "1\n"
