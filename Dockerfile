# Install everything here. Nothing of this stage but the result is kept.
FROM ghcr.io/astral-sh/uv:0.13-python3.14-trixie-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /mymi
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.14-slim-trixie
COPY --from=build /mymi/.venv /mymi/.venv
ENV PATH="/mymi/.venv/bin:$PATH" PYTHONUNBUFFERED=1 HOST=0.0.0.0
# The number of visitors is here, if the blog counts them.
ENV MYMI_STATE=/state
RUN install --directory --owner=10001 --group=10001 /state
# A number, because this user needs no name and no home.
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
    CMD ["python", "-c", "import os, urllib.request as web; web.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\") or 8000}/health', timeout=4)"]
CMD ["mymi", "serve", "/blog"]
