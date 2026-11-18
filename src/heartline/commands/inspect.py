"""`heartline inspect`: look at what is stored without writing a query."""

from typing import Annotated

import typer

from heartline.commands.group import make_app
from heartline.commands.opening import open_readonly as _open
from heartline.commands.options import DEFAULT_DB, DbOption, JsonOption
from heartline.commands.render import console, plain, print_json, span, table, utc
from heartline.store import queries

app = make_app(help="Look at the stored heartbeats and rejects.", no_args_is_help=True)

SubjectOption = Annotated[
    str | None, typer.Option(help="Only this subject. Every subject when left out.")
]
LimitOption = Annotated[int, typer.Option(min=1, help="How many rows to show.")]
RAW_WIDTH = 80


@app.command()
def stats(
    subject: SubjectOption = None, as_json: JsonOption = False, db: DbOption = DEFAULT_DB
) -> None:
    """Row count, time range and the most common categories, types, formats and editors."""
    with _open(db) as con:
        result = queries.stats(con, subject)
    if as_json:
        print_json(_stats_dict(result))
        return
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
def head(
    subject: SubjectOption = None,
    limit: LimitOption = 10,
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """The earliest heartbeats, in time order."""
    with _open(db) as con:
        rows = queries.head(con, subject, limit)
    if as_json:
        print_json([dict(zip(queries.HEAD_COLUMNS, row, strict=True)) for row in rows])
        return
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
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Rows that could not be read, with the reason and the row as the file had it."""
    with _open(db) as con:
        rows = queries.rejects(con, import_id, limit)
    if as_json:
        print_json([reject._asdict() for reject in rows])
        return
    listing = table(None, "import", "row", "reason", "row as read")
    for reject in rows:
        listing.add_row(
            str(reject.import_id),
            str(reject.row_index),
            plain(reject.error),
            plain(_shortened(reject.raw)),
        )
    console().print(listing)


def _stats_dict(result: queries.Stats) -> dict:
    return {
        "rows": result.rows,
        "first": result.first,
        "last": result.last,
        "counts": {
            column: [{"value": value, "rows": rows} for value, rows in counts]
            for column, counts in result.counts.items()
        },
    }


def _shortened(text: str | None) -> str:
    if text is None or len(text) <= RAW_WIDTH:
        return text or ""
    return text[: RAW_WIDTH - 3] + "..."
