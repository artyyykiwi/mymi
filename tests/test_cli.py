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
from mymi.blog import settings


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
    root: pathlib.Path, *options: str, name: str = "serve"
) -> Iterator[tuple[subprocess.Popen[bytes], str]]:
    """Runs a command as its own process, until it answers."""
    port = free_port()
    command = [sys.executable, "-m", "mymi", name, str(root)]
    process = subprocess.Popen([*command, "--port", str(port), *options])
    address = f"http://127.0.0.1:{port}/"
    try:
        for _ in range(100):
            with contextlib.suppress(httpx.TransportError):
                httpx.get(address)
                break
            assert process.poll() is None, f"mymi {name} stopped by itself"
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
    assert f"mymi dev {root}" in capsys.readouterr().out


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
    assert capsys.readouterr().out.endswith("mymi dev 'my blog'\n")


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
    address = {"host": "127.0.0.1", "port": 8000}
    assert started == {**address, "workers": 1, "server_header": False}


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
    always = {"factory": True, "server_header": False}
    assert started == {**always, **variables}

    arguments = ["--host", "127.0.0.3", "--port", "9001", "--workers", "4"]
    assert cli.main(["serve", str(blog), *arguments]) == 0
    options = {"host": "127.0.0.3", "port": 9001, "workers": 4}
    assert started == {**always, **options}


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
        "import pathlib, sys; from mymi.web import site;"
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


HEADER = "---\ntitle: a\ndate: 2026-12-25\n---\n"


def test_check_shows_all_mistakes_at_once(
    blog: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (blog / "posts/a.md").write_text(f"{HEADER}[b](/hallo)\n$\\x$", "utf-8")
    (blog / "posts/b.md").write_text("---\ntaggs: x\n---\n", "utf-8")
    with pytest.raises(SystemExit, match="1"):
        cli.main(["check", str(blog)])
    assert capsys.readouterr().out.splitlines() == [
        (
            "mymi.toml:6: warning: 'url' is still http://localhost:8000. The "
            "feed and shared links need the real address"
        ),
        (
            "posts/a.md:5: error: this link goes nowhere: /hallo. Did you "
            "mean '/hello'?"
        ),
        (
            "posts/a.md:6: error: this formula has a mistake: Undefined "
            "control sequence: \\x"
        ),
        (
            "posts/b.md:1: error: 'date' is missing. Add a line such as "
            "date: 2026-12-26"
        ),
        (
            "posts/b.md:1: error: 'title' is missing. Add a line such as "
            "title: ping"
        ),
        (
            "posts/b.md:2: error: there is no setting called 'taggs'. Did you "
            "mean 'tags'?"
        ),
        "2 live, 0 drafts, 0 scheduled. 5 errors, 1 warning.",
    ]


def test_check_counts_posts_and_is_quiet_about_a_real_address(
    blog: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MYMI_URL", "https://example.com")
    draft = HEADER.replace("---\n", "---\ndraft: true\n", 1)
    (blog / "posts/a.md").write_text(draft, "utf-8")
    later = HEADER.replace("2026", "2999")
    (blog / "posts/b.md").write_text(later, "utf-8")
    assert cli.main(["check", str(blog)]) == 0
    assert capsys.readouterr().out == (
        "1 live, 1 draft, 1 scheduled. 0 errors.\n"
    )


@pytest.mark.parametrize("workers", ["1", "2"])
def test_a_blog_with_mistakes_does_not_start(
    blog: pathlib.Path,
    started: dict[str, object],
    capsys: pytest.CaptureFixture[str],
    workers: str,
) -> None:
    (blog / "posts/a.md").write_text("hi", "utf-8")
    with pytest.raises(SystemExit, match="1"):
        cli.main(["serve", str(blog), "--workers", workers])
    assert not started
    assert "posts/a.md:1: error: " in capsys.readouterr().err


@pytest.mark.parametrize(
    ("title", "name", "line"),
    [
        ("my first bot", "my-first-bot", "title: my first bot"),
        ("What's new: C++ & _x_!", "whats-new-c-x", None),
        ("  Crème   brûlée ", "creme-brulee", "title: Crème brûlée"),
        ("日本語 ガイド", "日本語-ガイド", "title: 日本語 ガイド"),
        ("2026", "2026", "title: '2026'"),
    ],
)
def test_post_starts_a_draft(
    blog: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
    title: str,
    name: str,
    line: str | None,
) -> None:
    assert cli.main(["post", title, "--root", str(blog)]) == 0
    path = blog / f"posts/{name}.md"
    assert f"your post is in {path}\n" in capsys.readouterr().out
    assert line is None or line in path.read_text("utf-8").splitlines()
    assert cli.main(["check", str(blog)]) == 0
    assert "1 live, 1 draft, 0 scheduled" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("title", "message"),
    [
        ("hello!", "there is already a post in "),
        ("?!", "a title needs at least one letter or digit"),
        ("Feed", "the blog needs the address /feed itself"),
    ],
)
def test_post_never_overwrites(
    blog: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
    title: str,
    message: str,
) -> None:
    before = files(blog)
    assert cli.main(["post", title, "--root", str(blog)]) == 1
    assert message in capsys.readouterr().err
    assert files(blog) == before


def test_post_needs_a_blog(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["post", "x", "--root", str(tmp_path)]) == 1
    assert "mymi.toml" in capsys.readouterr().err
    assert not files(tmp_path)


def test_dev_follows_every_change(blog: pathlib.Path) -> None:
    (blog / "static/a.txt").touch()
    draft = blog / "posts/draft.md"
    draft.write_text("---\ntitle: d1\ndate: 2026-12-25\ndraft: true\n---\n")
    timeout = httpx.Timeout(10)
    with (
        serving(blog, name="dev") as (process, address),
        httpx.stream(
            "GET", f"{address}dev/changes", timeout=timeout
        ) as changes,
    ):
        lines = (line for line in changes.iter_lines() if "data: " in line)

        def show() -> str:
            version = next(lines).removeprefix("data: ")
            page = httpx.get(address).text
            assert f'data-version="{version}"' in page
            return page

        assert ">d1</a>" in (page := show())
        assert '<span class="state">draft</span>' in page
        assert "still" not in page
        # A changed, a new and a deleted post.
        draft.write_text(draft.read_text().replace("d1", "d2"), "utf-8")
        assert ">d2</a>" in show()
        (blog / "posts/new.md").write_text(HEADER + "[x](/no)", "utf-8")
        assert "posts/new.md:5: error: this link goes" in show()
        for file in ("files/a.txt", "og/new.png"):
            answer = httpx.get(address + file)
            assert answer.headers["cache-control"] == "no-cache"
        (blog / "posts/new.md").unlink()
        assert "posts/new.md" not in show()
        # With broken settings, the pages stay as they were.
        text = (blog / "mymi.toml").read_text("utf-8")
        (blog / "mymi.toml").write_text(text + "themme = 1", "utf-8")
        assert "there is no setting called &#39;themme&#39;" in (
            page := show()
        )
        assert ">d2</a>" in page
        (blog / "mymi.toml").write_text(text, "utf-8")
        assert "themme" not in show()
        # The open page doesn't keep the server from stopping.
        process.send_signal(signal.SIGINT)
        assert process.wait(timeout=5) == 0


def test_visitors_never_see_what_is_for_writing(blog: pathlib.Path) -> None:
    with serving(blog) as (_, address):
        assert "dev.js" not in httpx.get(address).text
        assert httpx.get(f"{address}dev/changes").status_code == 404
