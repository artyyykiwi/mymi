"""Tests for the number that visitors get."""

from collections.abc import Iterator
from concurrent import futures
import pathlib
import re
import sqlite3
import threading
import time

from litestar import testing
from litestar import types
import pytest
import watchfiles

from mymi import errors
from mymi.web import app
from mymi.web import dev
from mymi.web import site
from mymi.web import visitors

BROWSER = {
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Firefox/140.0",
}

type Client = testing.TestClient[types.ASGIApp]


def number(client: Client, path: str = "/", **headers: str) -> int | None:
    """Returns the number at the bottom of a page."""
    answer = client.get(path, headers=BROWSER | headers)
    assert answer.status_code == 200
    found = re.search(r"you are visitor number: <b>(\d+)</b>", answer.text)
    return int(found[1]) if found else None


@pytest.fixture
def state(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """Returns the folder for the number."""
    folder = tmp_path / "state"
    folder.mkdir()
    monkeypatch.setenv(visitors.FOLDER_VARIABLE, str(folder))
    return str(folder)


@pytest.fixture
def counting(blog: pathlib.Path, state: str) -> pathlib.Path:
    """Returns a blog that counts its visitors."""
    assert state
    path = blog / "mymi.toml"
    path.write_text("visitors = true\n" + path.read_text("utf-8"), "utf-8")
    return blog


@pytest.fixture
def client(counting: pathlib.Path) -> Iterator[Client]:
    """Returns a browser for a blog that counts."""
    with testing.TestClient(app.create_app(site.read(counting, {}))) as found:
        yield found


def test_every_visitor_gets_the_next_number_and_keeps_it(
    client: Client,
) -> None:
    pages = ("/", "/hello", "/search", "/search?q=hello", "/")
    assert [number(client, page) for page in pages] == [1] * 5
    client.cookies.clear()
    assert number(client, "/hello") == 2
    assert number(client) == 2


def test_the_cookie_holds_only_the_number(client: Client) -> None:
    answer = client.get("/", headers=BROWSER)
    cookie = answer.headers["set-cookie"]
    assert cookie.startswith("visitor=1; ")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Secure" not in cookie
    assert answer.headers["cache-control"] == "private, no-cache"
    # It would be gone after a year, even for somebody who comes daily.
    again = client.get("/", headers=BROWSER)
    assert again.headers["set-cookie"] == cookie
    assert again.headers["cache-control"] == "private, no-cache"


def test_the_cookie_is_for_https_only_if_the_blog_is(
    counting: pathlib.Path,
) -> None:
    blog = site.read(counting, {"MYMI_URL": "https://example.com"})
    with testing.TestClient(app.create_app(blog)) as client:
        # A program that says it is a browser forgets the other header.
        assert number(client) is None
        real = BROWSER | {"Sec-Fetch-Mode": "navigate"}
        cookie = client.get("/", headers=real).headers["set-cookie"]
    assert "Secure" in cookie
    assert "visitor=1;" in cookie


@pytest.mark.parametrize(
    "value", ["0", "01", "-1", "2", "9" * 30, "x", "1x", "<b>", ""]
)
def test_a_wrong_cookie_is_a_new_visitor(client: Client, value: str) -> None:
    assert number(client, Cookie=f"visitor={value}") == 1


@pytest.mark.parametrize(
    "headers",
    [
        {"User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1)"},
        {"User-Agent": "Mozilla/5.0 HeadlessChrome/140.0"},
        {"Accept": "*/*"},
    ],
)
def test_programs_are_not_counted(
    client: Client, headers: dict[str, str]
) -> None:
    answer = client.get("/", headers=BROWSER | headers)
    assert "visitor number" not in answer.text
    assert "set-cookie" not in answer.headers
    assert number(client) == 1


@pytest.mark.parametrize(
    ("method", "path", "headers"),
    [
        ("GET", "/feed.xml", {}),
        ("GET", "/sitemap.xml", {}),
        ("GET", "/health", {}),
        ("GET", "/hello.md", {}),
        ("GET", "/missing", {}),
        ("GET", "/", {"HX-Request": "true"}),
        ("HEAD", "/", {}),
    ],
)
def test_only_whole_pages_are_counted(
    client: Client, method: str, path: str, headers: dict[str, str]
) -> None:
    answer = client.request(method, path, headers=BROWSER | headers)
    assert "set-cookie" not in answer.headers
    client.cookies.clear()
    assert number(client) == 1


def test_the_number_is_still_there_after_a_restart(
    counting: pathlib.Path,
) -> None:
    for expected in (1, 2, 3):
        blog = site.read(counting, {})
        with testing.TestClient(app.create_app(blog)) as client:
            assert number(client) == expected


def test_nobody_is_counted_without_the_setting(
    blog: pathlib.Path, state: str
) -> None:
    with testing.TestClient(app.create_app(site.read(blog, {}))) as client:
        assert number(client) is None
        answer = client.get("/", headers=BROWSER)
    assert "set-cookie" not in answer.headers
    assert answer.headers["cache-control"] == "no-cache"
    assert not list(pathlib.Path(state).iterdir())


def test_who_writes_the_blog_is_no_visitor(
    counting: pathlib.Path, state: str
) -> None:
    workshop = dev.Workshop(counting, {}, lambda _: None)
    with testing.TestClient(app.create_preview(workshop)) as client:
        assert number(client) == 1
    assert not list(pathlib.Path(state).iterdir())


def test_every_number_is_given_out_once(tmp_path: pathlib.Path) -> None:
    # Two of them are like two processes.
    counters = [visitors.Counter(tmp_path / "x") for _ in range(2)]
    numbers: list[int] = []

    def visit(counter: visitors.Counter) -> None:
        numbers.extend(counter.add() for _ in range(50))

    threads = [
        threading.Thread(target=visit, args=[counter])
        for counter in counters * 2
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(numbers) == list(range(1, 201))
    assert counters[0].last() == 200
    for counter in counters:
        counter.close()


def test_several_processes_can_start_the_file_together(
    tmp_path: pathlib.Path,
) -> None:
    for turn in range(20):
        path = tmp_path / str(turn)
        with futures.ThreadPoolExecutor(8) as pool:
            counters = list(pool.map(visitors.Counter, [path] * 8))
        assert sorted(counter.add() for counter in counters) == [*range(1, 9)]
        for counter in counters:
            counter.close()


def test_a_page_does_not_wait_long_for_a_number(
    counting: pathlib.Path, state: str
) -> None:
    with testing.TestClient(app.create_app(site.read(counting, {}))) as client:
        path = pathlib.Path(state, visitors.FILE_NAME)
        other = sqlite3.connect(path, isolation_level=None)
        other.execute("BEGIN IMMEDIATE")
        start = time.perf_counter()
        assert number(client) is None
        assert time.perf_counter() - start < 2
        other.close()
        assert number(client) == 1


def test_a_phone_called_cubot_is_no_robot(client: Client) -> None:
    agent = "Mozilla/5.0 (Linux; Android 10; CUBOT NOTE 20) Chrome/140.0"
    assert number(client, **{"User-Agent": agent}) == 1


def test_a_new_number_is_no_change_of_the_blog(blog: pathlib.Path) -> None:
    for name in ("visitors.sqlite3", "visitors.sqlite3-wal"):
        path = str(blog / name)
        assert not dev.FILTER(watchfiles.Change.modified, path)
    assert dev.FILTER(watchfiles.Change.modified, str(blog / "mymi.toml"))


def test_a_folder_that_is_not_there_is_reported(
    counting: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(visitors.FOLDER_VARIABLE, str(counting / "nothing"))
    with pytest.raises(errors.BlogError, match="Set MYMI_STATE to a folder"):
        app.create_app(site.read(counting, {}))


def test_a_page_is_shown_even_if_counting_breaks(
    counting: pathlib.Path, capfd: pytest.CaptureFixture[str]
) -> None:
    counter = visitors.Counter()
    counter.close()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(visitors, "Counter", lambda _: counter)
        application = app.create_app(site.read(counting, {}))
    with testing.TestClient(application) as client:
        assert number(client) is None
    assert "counting a visitor broke" in capfd.readouterr().err
