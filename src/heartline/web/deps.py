"""What a route asks the app for: a database cursor of its own."""

from collections.abc import Iterator
from typing import Annotated

import duckdb
from fastapi import Depends, Request

from heartline.web.tables import TableCache


def cursor(request: Request) -> Iterator[duckdb.DuckDBPyConnection]:
    """A cursor on the app's read-only connection, closed after the request. A connection is not
    safe to share between the threads FastAPI runs a route in, a cursor on it is, and a cursor
    has temporary views of its own, which the engines make."""
    cur = request.app.state.con.cursor()
    try:
        yield cur
    finally:
        cur.close()


Cursor = Annotated[duckdb.DuckDBPyConnection, Depends(cursor)]


def tables(request: Request) -> TableCache:
    """The cohort tables the app has built so far."""
    return request.app.state.tables


Tables = Annotated[TableCache, Depends(tables)]
