"""The built dashboard, served beside the API from the same origin.

`npm --prefix web run build` writes the Vite build into `static/` next to this file. The directory
is not committed, and the wheel and the source distribution pick it up because the build backend
packs everything under the package.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

BUNDLED = Path(__file__).parent / "static"


def has_frontend(directory: Path) -> bool:
    """True when `directory` holds a built dashboard."""
    return (directory / "index.html").is_file()


def serve_frontend(app: FastAPI, directory: Path) -> None:
    """Serve `directory` at `/`, with `index.html` for `/`.

    This has to come after every route: a mount at `/` matches any path, so the routes added before
    it (`/api`, `/docs`, `/openapi.json`) win and an unknown path under `/api` is the same JSON 404
    as anywhere else.
    """
    app.mount("/", StaticFiles(directory=directory, html=True), name="frontend")
