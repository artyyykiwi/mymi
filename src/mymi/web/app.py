"""The web application: which address shows what."""

import asyncio
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
import contextlib
import logging
import os
import pathlib
import re
from typing import Annotated, Any, Final

import litestar
from litestar import datastructures
from litestar import di
from litestar import exceptions
from litestar import response
from litestar import static_files
from litestar import types
from litestar.params import FromPath
from litestar.params import QueryParameter
import litestar_htmx

from mymi import errors
from mymi.blog import settings
from mymi.web import assets
from mymi.web import delivery
from mymi.web import dev
from mymi.web import site
from mymi.web import visitors

ROOT_VARIABLE: Final = "MYMI_ROOT"
"""The environment variable that names the folder of the blog."""

_ONE_HOUR: Final = datastructures.CacheControlHeader(
    public=True, max_age=60 * 60
)
_ONE_YEAR: Final = datastructures.CacheControlHeader(
    public=True, max_age=365 * 24 * 60 * 60, immutable=True
)
_ALWAYS_ASK: Final = datastructures.CacheControlHeader(no_cache=True)
_BROKEN: Final = 500
_SEARCH_FIELD: Final = "search"
"""The `id` of the search form in the templates."""
_SEARCH_PAGE: Final = re.compile(r"https?://[^/]+/search(\?|$)")
_LOGGER: Final = logging.getLogger("mymi")

_Blog = di.NamedDependency[site.Site]
_Lifespan = Callable[
    [litestar.Litestar], contextlib.AbstractAsyncContextManager[None]
]
_Page = Annotated[str, QueryParameter(name="page")]
_Part = di.NamedDependency[bool]
_Visit = di.NamedDependency[visitors.Visit]
_Words = Annotated[str, QueryParameter(name="q")]


@litestar.get("/", media_type=litestar.MediaType.HTML, sync_to_thread=False)
def home(
    blog: _Blog, visit: _Visit, *, part: _Part, page: _Page = "1"
) -> litestar.Response[str]:
    """Shows the newest posts."""
    return _answer(blog.home(page, part=part, visitor=visit.number), visit)


@litestar.get(
    "/tags/{tag:str}",
    media_type=litestar.MediaType.HTML,
    sync_to_thread=False,
)
def topic(
    blog: _Blog,
    visit: _Visit,
    tag: FromPath[str],
    *,
    part: _Part,
    page: _Page = "1",
) -> litestar.Response[str]:
    """Shows the posts about one topic."""
    found = blog.topic(tag, page, part=part, visitor=visit.number)
    return _answer(found, visit)


@litestar.get(
    "/search", media_type=litestar.MediaType.HTML, sync_to_thread=False
)
def search(  # noqa: PLR0913 - Litestar fills them in.
    blog: _Blog,
    request: litestar_htmx.HTMXRequest,
    visit: _Visit,
    *,
    part: _Part,
    words: _Words = "",
    page: _Page = "1",
) -> litestar.Response[str]:
    """Shows the posts with some words."""
    found = blog.find(words, page, part=part, visitor=visit.number)
    answer = _answer(found, visit)
    if part and request.htmx.trigger == _SEARCH_FIELD:
        # A search is one step for the "back" button, and not many.
        before = request.headers.get("hx-current-url", "")
        name = "Replace" if _SEARCH_PAGE.match(before) else "Push"
        answer.headers[f"HX-{name}-Url"] = site.find_address(words)
        # Browsers would mix this header with that of an older answer.
        answer.headers["Cache-Control"] = "no-store"
    return answer


@litestar.get("/feed.xml", sync_to_thread=False)
def feed(blog: _Blog) -> litestar.Response[str]:
    """Shows the newest posts to feed readers."""
    return litestar.Response(blog.feed(), media_type="application/atom+xml")


@litestar.get("/sitemap.xml", sync_to_thread=False)
def sitemap(blog: _Blog) -> litestar.Response[str]:
    """Shows search engines where the pages are."""
    return litestar.Response(blog.sitemap(), media_type="application/xml")


@litestar.get(
    "/robots.txt", media_type=litestar.MediaType.TEXT, sync_to_thread=False
)
def robots(blog: _Blog) -> str:
    """Tells search engines what they may read."""
    return blog.robots()


# Drawing takes a moment, and other visitors shouldn't have to wait.
@litestar.get("/og/{name:str}", sync_to_thread=True)
def picture(blog: _Blog, name: FromPath[str]) -> litestar.Response[bytes]:
    """Shows the picture for a shared link."""
    found = None
    if name.endswith(".png"):
        found = blog.picture(name.removesuffix(".png"))
    keep = _ALWAYS_ASK if blog.preview else _ONE_HOUR
    return litestar.Response(
        _found(found),
        media_type="image/png",
        headers={"Cache-Control": keep.to_header()},
    )


@litestar.get("/{slug:str}", sync_to_thread=False)
def post(
    blog: _Blog,
    request: litestar_htmx.HTMXRequest,
    visit: _Visit,
    slug: FromPath[str],
) -> litestar.Response[str]:
    """Shows a post, or its Markdown to those who ask for it."""
    try:
        kind = request.accept.best_match(["text/html", "text/plain"])
    except (OverflowError, ValueError):
        # Only a program that looks for mistakes sends such a thing.
        kind = None
    if slug.endswith(".md") or kind == "text/plain":
        return litestar.Response(
            _found(blog.source(slug.removesuffix(".md"))),
            media_type=litestar.MediaType.TEXT,
            headers={"Vary": "Accept"},
        )
    answer = litestar.Response(
        _found(blog.post(slug, visitor=visit.number)),
        media_type=litestar.MediaType.HTML,
        headers={"Vary": "Accept"},
    )
    visit.finish(answer)
    return answer


def _wants_part(request: litestar_htmx.HTMXRequest) -> bool:
    """Whether htmx asks, which needs only the posts of a page."""
    return bool(request.htmx) and not request.htmx.history_restore_request


def _answer(page: str | None, visit: visitors.Visit) -> litestar.Response[str]:
    """Makes the answer for a page that htmx may ask for a part of."""
    answer = litestar.Response(
        _found(page),
        media_type=litestar.MediaType.HTML,
        headers={"Vary": "HX-Request, HX-History-Restore-Request"},
    )
    visit.finish(answer)
    return answer


@litestar.get(
    "/health",
    media_type=litestar.MediaType.TEXT,
    sync_to_thread=False,
    response_headers={"Cache-Control": "no-store"},
)
def health(blog: _Blog) -> str:
    """Says that the blog is running, to programs that watch it."""
    return f"ok, {blog.describe_size()}"


def _found[Found](found: Found | None) -> Found:
    if found is None:
        raise exceptions.NotFoundException
    return found


def create_app(blog: site.Site | None = None) -> types.ASGIApp:
    """Makes the application that shows a blog.

    An ASGI server can call this without arguments, for example with
    `uvicorn --factory mymi.web.app:create_app`.

    Args:
        blog: The blog. Without it, the environment variable `MYMI_ROOT`
            names the folder to read it from.

    Raises:
        errors.BlogError: There is a mistake in the blog, or nothing
            says where it is, or the number of visitors can't be saved.
    """
    found = blog or _read_blog()
    path = visitors.find_file(found.root, os.environ)
    counter = visitors.Counter(path if found.config.visitors else None)
    return _create(lambda: found, counter)


def create_preview(workshop: dev.Workshop) -> types.ASGIApp:
    """Makes the application for writing, with pages that reload."""

    @litestar.get("/dev/changes")
    async def changes() -> response.ServerSentEvent:
        """Tells an open page when the blog has changed."""
        return response.ServerSentEvent(workshop.versions())

    @contextlib.asynccontextmanager
    async def watch(_: litestar.Litestar) -> AsyncIterator[None]:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(workshop.watch())
            yield
            workshop.close()

    # Who writes is no visitor, so this number is not saved.
    return _create(
        lambda: workshop.blog,
        visitors.Counter(),
        [changes],
        [watch],
        files=_ALWAYS_ASK,
    )


def _create(
    get_blog: Callable[[], site.Site],
    counter: visitors.Counter,
    handlers: Sequence[types.ControllerRouterHandler] = (),
    lifespan: Sequence[_Lifespan] = (),
    *,
    files: datastructures.CacheControlHeader = _ONE_HOUR,
) -> types.ASGIApp:
    """Puts the routes and the error pages together.

    Args:
        get_blog: Returns the blog as it is right now.
        counter: Gives numbers to visitors.
        handlers: More routes.
        lifespan: What runs next to the application.
        files: How long browsers keep the pictures of the blog.
    """

    def provide_blog() -> site.Site:
        return get_blog()

    def provide_visit(
        request: litestar.Request[Any, Any, Any],
    ) -> visitors.Visit:
        secure = get_blog().config.url.startswith("https:")
        return visitors.Visit(request, counter, secure=secure)

    def show_missing(
        request: litestar.Request[Any, Any, Any], _: Exception
    ) -> litestar.Response[Any]:
        blog = get_blog()
        path = request.scope["path"]
        if target := blog.redirect(path):
            return response.Redirect(target, status_code=301)
        return _page(blog.missing(path), 404)

    def show_broken(
        request: litestar.Request[Any, Any, Any], error: Exception
    ) -> litestar.Response[str]:
        if (
            isinstance(error, exceptions.HTTPException)
            and error.status_code < _BROKEN
        ):
            # The visitor asked for something odd, and nothing broke.
            page = get_blog().missing(request.scope["path"])
            return _page(page, error.status_code, error.headers)
        _LOGGER.error("%s broke", request.url.path, exc_info=error)
        return _page(get_blog().broken(), _BROKEN)

    def stay_inside(
        connection: litestar.connection.ASGIConnection[Any, Any, Any, Any],
        _: object,
    ) -> None:
        """Refuses links in `static/` that lead out of it."""
        folder = (get_blog().root / settings.STATIC).resolve()
        name = str(connection.path_params["file_path"]).lstrip("/")
        if not (folder / name).resolve().is_relative_to(folder):
            raise exceptions.NotFoundException

    # A name that is too long for the disk, or has a zero byte in it.
    no_such_file: types.ExceptionHandlersMap = {
        exceptions.InternalServerException: show_missing,
        ValueError: show_missing,
    }
    application = litestar.Litestar(
        route_handlers=[
            home,
            topic,
            search,
            post,
            feed,
            sitemap,
            robots,
            picture,
            health,
            static_files.create_static_files_router(
                assets.find_root(),
                [assets.FOLDER],
                cache_control=_ONE_YEAR,
                exception_handlers=no_such_file,
            ),
            static_files.create_static_files_router(
                "/files",
                [get_blog().root / settings.STATIC],
                name="files",
                cache_control=files,
                exception_handlers=no_such_file,
                guards=[stay_inside],
            ),
            *handlers,
        ],
        request_class=litestar_htmx.HTMXRequest,
        dependencies={
            "blog": di.Provide(provide_blog, sync_to_thread=False),
            "part": di.Provide(_wants_part, sync_to_thread=False),
            "visit": di.Provide(provide_visit, sync_to_thread=False),
        },
        exception_handlers={404: show_missing, Exception: show_broken},
        lifespan=lifespan,
        on_shutdown=[counter.close],
        openapi_config=None,
    )
    return delivery.Delivery(application)


def _read_blog() -> site.Site:
    folder = os.environ.get(ROOT_VARIABLE)
    if not folder:
        raise errors.BlogError(
            f"{ROOT_VARIABLE} is not set. Set it to the folder of the blog"
        )
    blog = site.read(pathlib.Path(folder), os.environ)
    if blog.has_errors:
        raise errors.BlogError(f"the blog has mistakes\n{blog.report()}")
    return blog


def _page(
    text: str, status: int, headers: Mapping[str, str] | None = None
) -> litestar.Response[str]:
    return litestar.Response(
        text,
        status_code=status,
        media_type=litestar.MediaType.HTML,
        headers=headers,
    )
