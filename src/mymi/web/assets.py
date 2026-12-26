"""The styles, scripts and fonts of the engine, and their addresses."""

import functools
import hashlib
import pathlib
from typing import Final

FOLDER: Final = pathlib.Path(__file__).parent / "static"


@functools.cache
def find_root() -> str:
    """Returns the address that all these files are below.

    It has a part that changes with the content of the files. So the
    browser can keep them for a year. Files find each other because
    they use relative addresses.
    """
    summary = hashlib.sha256()
    for path in sorted(FOLDER.rglob("*")):
        if path.is_file():
            summary.update(path.relative_to(FOLDER).as_posix().encode())
            summary.update(path.read_bytes())
    return f"/static/{summary.hexdigest()[:10]}"
