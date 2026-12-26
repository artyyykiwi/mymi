"""The web application: which address shows what."""

import os
import pathlib
from typing import Final

import litestar
from litestar import di
from litestar import static_files

from mymi import errors
from mymi import settings
from mymi import site

ROOT_VARIABLE: Final = "MYMI_ROOT"
"""The environment variable that names the folder of the blog."""

_STATIC: Final = pathlib.Path(__file__).parent / "static"


@litestar.get("/", media_type=litestar.MediaType.HTML, sync_to_thread=False)
def home(blog: di.NamedDependency[site.Site]) -> str:
    """Shows the home page."""
    return blog.home()


def create_app(root: pathlib.Path | None = None) -> litestar.Litestar:
    """Reads a blog and makes the application that shows it.

    An ASGI server can call this without arguments, for example with
    `uvicorn --factory mymi.app:create_app`.

    Args:
        root: The folder of the blog. Without it, the environment
            variable `MYMI_ROOT` names the folder.

    Raises:
        errors.BlogError: There is a mistake in the blog, or nothing
            says where it is.
    """
    if root is None:
        folder = os.environ.get(ROOT_VARIABLE)
        if not folder:
            raise errors.BlogError(
                f"{ROOT_VARIABLE} is not set. Set it to the folder of the blog"
            )
        root = pathlib.Path(folder)
    blog = site.Site(settings.load(root, os.environ))

    def provide_blog() -> site.Site:
        return blog

    return litestar.Litestar(
        route_handlers=[
            home,
            static_files.create_static_files_router("/static", [_STATIC]),
        ],
        dependencies={"blog": di.Provide(provide_blog, sync_to_thread=False)},
        openapi_config=None,
    )
