"""One running blog: what it knows, and how it fills in templates."""

import pathlib
from typing import Final

import jinja2

from mymi import settings

_TEMPLATES: Final = pathlib.Path(__file__).parent / "templates"


class Site:
    """Holds everything that pages are made from."""

    def __init__(self, config: settings.Settings) -> None:
        """Gets the templates ready."""
        self.config = config
        self._templates = jinja2.Environment(
            loader=jinja2.FileSystemLoader(_TEMPLATES),
            autoescape=True,
            undefined=jinja2.StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def home(self) -> str:
        """Returns the home page as HTML."""
        return self._render("home.html")

    def _render(self, name: str) -> str:
        return self._templates.get_template(name).render(config=self.config)
