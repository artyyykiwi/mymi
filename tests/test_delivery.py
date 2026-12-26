"""Tests for what every answer has: safety, caching, compression."""

from collections.abc import Iterator
from html import parser
import pathlib
import re
import shutil
import typing

from litestar import testing
from litestar import types
import pytest

from mymi.web import app
from mymi.web import assets
from mymi.web import site
from mymi.web import themes

EXAMPLE = pathlib.Path(__file__).parents[1] / "example"
PAGES = ("/", "/tags/phobos", "/search?q=bot", "/ping", "/everything")
FILES = ("/feed.xml", "/sitemap.xml", "/robots.txt", "/ping.md", "/health")

type Client = testing.TestClient[types.ASGIApp]


@pytest.fixture(scope="module")
def client() -> Iterator[Client]:
    """Returns a browser for the example blog."""
    with testing.TestClient(app.create_app(site.read(EXAMPLE, {}))) as client:
        yield client


class _Page(parser.HTMLParser):
    """Collects what a page loads, and what the policy would block."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.loads: list[str] = []
        self.blocked: list[str] = []
        self.feed(text)

    @typing.override
    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        values = dict(attrs)
        if tag == "style" or (tag == "script" and "src" not in values):
            self.blocked.append(tag)
        self.blocked += [name for name in values if name.startswith("on")]
        # A link in the text loads nothing until somebody follows it.
        if tag == "link" and values.get("rel") in {"canonical", "alternate"}:
            return
        names = ["src", "srcset", "poster", "data"]
        if tag in {"link", "use", "image"}:
            names.append("href")
        self.loads += [values[name] or "" for name in names if name in values]


@pytest.mark.parametrize("theme", themes.THEMES)
def test_every_page_works_in_every_theme(
    tmp_path: pathlib.Path, theme: str
) -> None:
    shutil.copytree(EXAMPLE, tmp_path, dirs_exist_ok=True)
    blog = site.read(tmp_path, {"MYMI_THEME": theme})
    posts = [f"/{path.stem}" for path in (tmp_path / "posts").glob("*.md")]
    with testing.TestClient(app.create_app(blog)) as client:
        for address in (*PAGES, *posts, "/nothing"):
            answer = client.get(address)
            hidden = address in {"/nothing", "/restart"}
            assert answer.status_code == (404 if hidden else 200), address
            assert "</html>" in answer.text
            page = _Page(answer.text)
            assert page.blocked == []
            assert len(page.loads) > 5
            for file in page.loads:
                if not file.startswith("data:"):
                    assert re.match(r"/(?!/)", file), file
                    assert client.get(file).status_code == 200, file
        for address in FILES:
            assert client.get(address).status_code == 200


def test_security_headers_are_on_every_answer(client: Client) -> None:
    tag = client.get("/ping").headers["etag"]
    answers = [
        *(client.get(address) for address in (*PAGES, *FILES)),
        client.get("/files/avatar.jpg"),
        client.get("/og/ping.png"),
        client.get(f"{assets.find_root()}/mymi.js"),
        client.get("/ping", headers={"If-None-Match": tag}),
        client.get("/nothing"),
        client.get("/nothing/at/all.txt"),
        client.get("/files/nothing.png"),
        client.post("/ping"),
        client.options("/ping"),
        client.head("/ping"),
    ]
    codes = {answer.status_code for answer in answers}
    assert codes == {200, 204, 304, 404, 405}
    for answer in answers:
        policy = answer.headers["content-security-policy"]
        assert policy.startswith("default-src 'none'; script-src 'self'; ")
        assert "eval" not in policy
        assert policy.count("unsafe") == 1
        assert "style-src-attr 'unsafe-inline'" in policy
        assert "frame-ancestors 'none'" in policy
        assert answer.headers["x-content-type-options"] == "nosniff"
        assert "referrer-policy" in answer.headers
        assert "permissions-policy" in answer.headers
        assert "cross-origin-opener-policy" in answer.headers


def test_a_bug_has_the_headers_too(monkeypatch: pytest.MonkeyPatch) -> None:
    blog = site.read(EXAMPLE, {})
    monkeypatch.setattr(blog, "home", lambda *_, **_more: 1 / 0)
    with testing.TestClient(app.create_app(blog)) as client:
        answer = client.get("/")
    assert answer.status_code == 500
    assert "content-security-policy" in answer.headers
    assert "etag" not in answer.headers


@pytest.mark.parametrize(
    "address", ["/", "/ping", "/feed.xml", "/files/avatar.jpg", "/og/ping.png"]
)
def test_unchanged_pages_are_not_sent_again(
    client: Client, address: str
) -> None:
    first = client.get(address)
    tag = first.headers["etag"]
    for known in (tag, f'"other", {tag}', tag.removeprefix("W/"), "*"):
        again = client.get(address, headers={"If-None-Match": known})
        assert again.status_code == 304
        assert again.content == b""
        assert again.headers["etag"] == tag
        assert again.headers["cache-control"] == first.headers["cache-control"]
        assert "content-length" not in again.headers
    changed = client.get(address, headers={"If-None-Match": 'W/"old"'})
    assert changed.status_code == 200
    assert changed.content == first.content


def test_missing_pages_are_never_unchanged(client: Client) -> None:
    answer = client.get("/nothing", headers={"If-None-Match": "*"})
    assert answer.status_code == 404
    assert "did you" in answer.text or "nothing" in answer.text


def test_the_browser_keeps_what_can_not_change(client: Client) -> None:
    def ask(address: str) -> str:
        return str(client.get(address).headers["cache-control"])

    for address in (*PAGES, "/feed.xml", "/nothing"):
        assert ask(address) == "no-cache"
    for address in ("/files/avatar.jpg", "/og/ping.png"):
        assert ask(address) == "max-age=3600, public"
    styles = re.findall(r'href="(/static/[^"]+)"', client.get("/maths").text)
    assert len(styles) > 2
    for address in styles:
        assert "max-age=31536000" in ask(address)
        assert "immutable" in ask(address)
    assert ask("/health") == "no-store"


def test_the_address_of_own_styles_changes_with_them(
    blog: pathlib.Path,
) -> None:
    (blog / "mymi.toml").write_text('custom_css = "my own.css"', "utf-8")
    addresses = []
    for colour in ("red", "blue"):
        (blog / "static/my own.css").write_text(f"p {{color: {colour}}}")
        with testing.TestClient(app.create_app(site.read(blog, {}))) as client:
            page = client.get("/").text
            addresses += re.findall(r'"(/files/my%20own.css[^"]*)"', page)
            assert colour in client.get(addresses[-1]).text
    assert len(set(addresses)) == 2


def test_texts_are_sent_compressed(client: Client) -> None:
    packed = {"Accept-Encoding": "gzip, deflate, br"}
    plain = {"Accept-Encoding": "identity"}
    styles = f"{assets.find_root()}/layout.css"
    for address in ("/", "/ping", "/ping.md", "/feed.xml", styles):
        small = client.get(address, headers=packed)
        large = client.get(address, headers=plain)
        assert small.headers["content-encoding"] == "gzip"
        assert "content-encoding" not in large.headers
        assert small.content == large.content
        sizes = [int(a.headers["content-length"]) for a in (small, large)]
        assert sizes[0] < sizes[1] / 1.5
        assert "Accept-Encoding" in small.headers["vary"]
        assert "Accept-Encoding" in large.headers["vary"]


@pytest.mark.parametrize(
    ("accepted", "is_packed"),
    [("*", True), ("gzip;q=0.5", True), ("gzip;q=0", False), ("br", False)],
)
def test_browsers_decide_about_compression(
    client: Client, accepted: str, *, is_packed: bool
) -> None:
    answer = client.get("/", headers={"Accept-Encoding": accepted})
    assert ("content-encoding" in answer.headers) == is_packed


def test_pictures_and_short_texts_are_not_compressed(client: Client) -> None:
    for address in ("/files/avatar.jpg", "/og/ping.png", "/health"):
        assert "content-encoding" not in client.get(address).headers


def test_programs_can_ask_for_the_headers_only(
    client: Client, tmp_path: pathlib.Path
) -> None:
    for address in ("/ping", "/files/avatar.jpg", "/og/ping.png", "/nothing"):
        full, short = client.get(address), client.head(address)
        assert short.content == b""
        assert short.status_code == full.status_code
        for name in ("content-length", "content-type", "etag"):
            assert short.headers.get(name) == full.headers.get(name)
    # Large files are sent in pieces.
    shutil.copytree(EXAMPLE, tmp_path, dirs_exist_ok=True)
    large = bytes(range(256)) * 4096 * 3
    (tmp_path / "static/large.bin").write_bytes(large)
    with testing.TestClient(app.create_app(site.read(tmp_path, {}))) as other:
        answer = other.get("/files/large.bin")
        assert answer.content == large
        assert other.head("/files/large.bin").content == b""
        known = {"If-None-Match": answer.headers["etag"]}
        again = other.get("/files/large.bin", headers=known)
        assert (again.status_code, again.content) == (304, b"")


@pytest.mark.parametrize("root", ["/files", assets.find_root()])
@pytest.mark.parametrize(
    "path",
    [
        "../mymi.toml",
        "%2e%2e/mymi.toml",
        "..%2fmymi.toml",
        "%2e%2e%2fposts%2frestart.md",
        "%252e%252e%252fmymi.toml",
        "..%5cmymi.toml",
        "%2fetc%2fpasswd",
        "/etc/passwd",
        "avatar.jpg%00",
        "....//mymi.toml",
        "avatar.jpg/more",
        "long" * 100,
        "",
        ".",
    ],
)
def test_files_outside_static_can_not_be_read(
    client: Client, root: str, path: str
) -> None:
    answer = client.get(f"{root}/{path}")
    assert answer.status_code == 404
    assert "</html>" in answer.text


def test_health_says_ok(client: Client) -> None:
    answer = client.get("/health")
    assert answer.text == "ok, 5 posts"
    assert answer.headers["content-type"] == "text/plain; charset=utf-8"
