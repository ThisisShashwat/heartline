"""`heartline inspect`: look at what is stored without writing a query."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated

import duckdb
import typer

from heartline.commands.options import DEFAULT_DB, DbOption
from heartline.commands.render import console, fail, plain, span, table, utc
from heartline.store import queries
from heartline.store.connect import connect
from heartline.store.migrate import has_schema_version

app = typer.Typer(help="Look at the stored heartbeats and rejects.", no_args_is_help=True)

SubjectOption = Annotated[
    str | None, typer.Option(help="Only this subject. Every subject when left out.")
]
LimitOption = Annotated[int, typer.Option(min=1, help="How many rows to show.")]
RAW_WIDTH = 80


@app.command()
def stats(subject: SubjectOption = None, db: DbOption = DEFAULT_DB) -> None:
    """Row count, time range and the most common categories, types, formats and editors."""
    with _open(db) as con:
        result = queries.stats(con, subject)
    overview = table(None, "rows", "time range (UTC)")
    overview.add_row(str(result.rows), span(result.first, result.last))
    console().print(overview)
    for column, counts in result.counts.items():
        if counts:
            groups = table(None, column, "rows")
            for value, rows in counts:
                groups.add_row(plain("(none)" if value is None else value), str(rows))
            console().print(groups)


@app.command()
def head(subject: SubjectOption = None, limit: LimitOption = 10, db: DbOption = DEFAULT_DB) -> None:
    """The earliest heartbeats, in time order."""
    with _open(db) as con:
        rows = queries.head(con, subject, limit)
    listing = table(None, *queries.HEAD_COLUMNS)
    for time, *rest in rows:
        listing.add_row(utc(time, milliseconds=True), *(plain(value) for value in rest))
    console().print(listing)


@app.command()
def rejects(
    import_id: Annotated[
        int | None, typer.Option(help="Only the rows rejected by this import.")
    ] = None,
    limit: LimitOption = 20,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Rows that could not be read, with the reason and the row as the file had it."""
    with _open(db) as con:
        rows = queries.rejects(con, import_id, limit)
    listing = table(None, "import", "row", "reason", "row as read")
    for reject in rows:
        listing.add_row(
            str(reject.import_id),
            str(reject.row_index),
            plain(reject.error),
            plain(_shortened(reject.raw)),
        )
    console().print(listing)


@contextmanager
def _open(db: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    if not db.exists():
        fail(f"no database at {db}. Run `heartline import` first.")
    with closing(connect(db, read_only=True)) as con:
        if not has_schema_version(con):
            fail(f"{db} is not a heartline database.")
        yield con


def _shortened(text: str | None) -> str:
    if text is None or len(text) <= RAW_WIDTH:
        return text or ""
    return text[: RAW_WIDTH - 3] + "..."
