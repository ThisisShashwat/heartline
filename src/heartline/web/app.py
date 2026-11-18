"""The FastAPI app: one read-only connection to the database, and the routes over it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.routing import APIRoute

from heartline import __version__
from heartline.store.connect import connect
from heartline.store.migrate import has_schema_version
from heartline.web.routes import database


def create_app(db: Path) -> FastAPI:
    """An app that reads `db`, opened read-only when the app starts and closed when it stops.

    Starting fails with an error naming `db` when it is not a heartline database.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        con = connect(db, read_only=True)
        try:
            if not has_schema_version(con):
                raise ValueError(f"{db} is not a heartline database")
            app.state.con = con
            yield
        finally:
            con.close()

    app = FastAPI(
        title="heartline",
        version=__version__,
        description="Read-only views of a heartline database. Times are epoch seconds.",
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
    )
    app.include_router(database.router)
    return app


def _operation_id(route: APIRoute) -> str:
    """The route's function name, so that the generated TypeScript client has `summary` and not
    `summary_api_summary_get`."""
    return route.name
