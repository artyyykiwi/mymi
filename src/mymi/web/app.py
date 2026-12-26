"""The web application: which address shows what."""

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
import contextlib
import logging
import os
import pathlib
from typing import Annotated, Any, Final

import litestar
from litestar import di
from litestar import exceptions
from litestar import response
from litestar import static_files
from litestar import types
from litestar.params import FromPath
from litestar.params import QueryParameter

from mymi import errors
from mymi.blog import settings
from mymi.web import dev
from mymi.web import site

ROOT_VARIABLE: Final = "MYMI_ROOT"
"""The environment variable that names the folder of the blog."""

_STATIC: Final = pathlib.Path(__file__).parent / "static"
_LOGGER: Final = logging.getLogger("mymi")

_Blog = di.NamedDependency[site.Site]
_Lifespan = Callable[
    [litestar.Litestar], contextlib.AbstractAsyncContextManager[None]
]
_Page = Annotated[str, QueryParameter(name="page")]


@litestar.get("/", media_type=litestar.MediaType.HTML, sync_to_thread=False)
def home(blog: _Blog, page: _Page = "1") -> str:
    """Shows the newest posts."""
    return _found(blog.home(page))


@litestar.get(
    "/tags/{tag:str}",
    media_type=litestar.MediaType.HTML,
    sync_to_thread=False,
)
def topic(blog: _Blog, tag: FromPath[str], page: _Page = "1") -> str:
    """Shows the posts about one topic."""
    return _found(blog.topic(tag, page))


@litestar.get(
    "/{slug:str}", media_type=litestar.MediaType.HTML, sync_to_thread=False
)
def post(blog: _Blog, slug: FromPath[str]) -> str:
    """Shows a post."""
    return _found(blog.post(slug))


def _found(page: str | None) -> str:
    if page is None:
        raise exceptions.NotFoundException
    return page


def create_app(blog: site.Site | None = None) -> litestar.Litestar:
    """Makes the application that shows a blog.

    An ASGI server can call this without arguments, for example with
    `uvicorn --factory mymi.web.app:create_app`.

    Args:
        blog: The blog. Without it, the environment variable `MYMI_ROOT`
            names the folder to read it from.

    Raises:
        errors.BlogError: There is a mistake in the blog, or nothing
            says where it is.
    """
    found = blog or _read_blog()
    return _create(lambda: found)


def create_preview(workshop: dev.Workshop) -> litestar.Litestar:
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

    return _create(lambda: workshop.blog, [changes], [watch])


def _create(
    get_blog: Callable[[], site.Site],
    handlers: Sequence[types.ControllerRouterHandler] = (),
    lifespan: Sequence[_Lifespan] = (),
) -> litestar.Litestar:
    """Puts the routes and the error pages together."""

    def provide_blog() -> site.Site:
        return get_blog()

    def show_missing(
        request: litestar.Request[Any, Any, Any], _: Exception
    ) -> litestar.Response[str]:
        return _page(get_blog().missing(request.url.path), 404)

    def show_broken(
        request: litestar.Request[Any, Any, Any], error: Exception
    ) -> litestar.Response[str]:
        if isinstance(error, exceptions.HTTPException):
            # The visitor asked for something odd, and nothing broke.
            page = get_blog().missing(request.url.path)
            return _page(page, error.status_code)
        _LOGGER.error("%s broke", request.url.path, exc_info=error)
        return _page(get_blog().broken(), 500)

    return litestar.Litestar(
        route_handlers=[
            home,
            topic,
            post,
            static_files.create_static_files_router("/static", [_STATIC]),
            static_files.create_static_files_router(
                "/files", [get_blog().root / settings.STATIC], name="files"
            ),
            *handlers,
        ],
        dependencies={"blog": di.Provide(provide_blog, sync_to_thread=False)},
        exception_handlers={404: show_missing, Exception: show_broken},
        lifespan=lifespan,
        openapi_config=None,
    )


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


def _page(text: str, status: int) -> litestar.Response[str]:
    return litestar.Response(
        text, status_code=status, media_type=litestar.MediaType.HTML
    )
