"""What several tests share."""

import pathlib

import pytest

from mymi.blog import starter


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hides the variables of the computer that runs the tests.

    An empty variable counts as not set. Setting them, and not deleting
    them, also takes back what `mymi serve` changes during a test.
    """
    for name in (
        "HOST",
        "MYMI_ROOT",
        "MYMI_STATE",
        "MYMI_THEME",
        "MYMI_URL",
        "PORT",
        "WEB_CONCURRENCY",
    ):
        monkeypatch.setenv(name, "")


@pytest.fixture
def blog(tmp_path: pathlib.Path) -> pathlib.Path:
    """Returns the folder of a new blog."""
    root = tmp_path / "blog"
    starter.create(root)
    return root
