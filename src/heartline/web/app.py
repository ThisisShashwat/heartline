"""The FastAPI app: one read-only connection to the database, and the routes over it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from heartline import __version__
from heartline.store.connect import connect
from heartline.store.migrate import has_schema_version
from heartline.web.frontend import BUNDLED, has_frontend, serve_frontend
from heartline.web.routes import (
    cohort,
    database,
    durations,
    features,
    flags,
    heartbeats,
    runs,
    sessions,
)
from heartline.web.tables import TableCache


def create_app(db: Path, frontend: Path = BUNDLED) -> FastAPI:
    """An app that reads `db`, opened read-only when the app starts and closed when it stops.

    Starting fails with an error naming `db` when it is not a heartline database. The built
    dashboard in `frontend` is served at `/` when it exists, and a checkout where it was never
    built has the API alone.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        con = connect(db, read_only=True)
        try:
            if not has_schema_version(con):
                raise ValueError(f"{db} is not a heartline database")
            app.state.con = con
            app.state.tables = TableCache()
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
    app.add_exception_handler(ValueError, _bad_request)
    for router in (
        database.router,
        heartbeats.router,
        sessions.router,
        durations.router,
        features.router,
        flags.router,
        runs.router,
        cohort.router,
    ):
        app.include_router(router)
    app.openapi = _schema_not_required(app.openapi)
    if has_frontend(frontend):
        serve_frontend(app, frontend)
    return app


def _schema_not_required(openapi):
    """`app.openapi` with the `schema` key of every answer left out of `required`. Each answer names
    itself (`heartline.<name>/<major>`, docs/schemas.md), but a consumer that builds one, as a test
    of the dashboard does, should not have to, and a key added later is optional by the rule."""

    def document() -> dict:
        found = openapi()
        for model in found.get("components", {}).get("schemas", {}).values():
            if "schema" in model.get("required", []):
                model["required"].remove("schema")
            # a default would make the generated TypeScript type require it again
            model.get("properties", {}).get("schema", {}).pop("default", None)
        return found

    return document


def _operation_id(route: APIRoute) -> str:
    """The route's function name, so that the generated TypeScript client has `summary` and not
    `summary_api_summary_get`."""
    return route.name


async def _bad_request(request: Request, error: Exception) -> JSONResponse:
    """A value the user chose wrongly (an engine, a zone, a subject): a 400 with the reason, which
    is what the command line prints after `error:`."""
    return JSONResponse({"detail": str(error)}, status_code=400)
