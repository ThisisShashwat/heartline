"""`heartline schema`: the JSON Schema of every document heartline prints (docs/schemas.md).

The files are generated from the models by `scripts/dump_schemas.py`, committed, and packed in the
wheel, so this prints them as they are and needs neither the models nor scikit-learn.
"""

from importlib.resources import files
from typing import Annotated

import typer

from heartline.commands.render import console, plain, table
from heartline.schemas.registry import ENTRIES, Entry, by_name


def schema(
    name: Annotated[
        str | None,
        typer.Argument(help="A schema, by its name (days) or its string (heartline.days/1)."),
    ] = None,
    listing: Annotated[
        bool, typer.Option("--list", help="List every schema: its name, major version and source.")
    ] = False,
) -> None:
    """Print the JSON Schema of one document, or list them all.

    A schema name is what a document's `schema` key says, without `heartline.` and the major
    version. With no name, the list is printed.
    """
    if listing or name is None:
        _print_list()
        return
    typer.echo(_text(_entry(name)), nl=False)


def _entry(asked: str) -> Entry:
    """The entry for a name or a schema string. Raises ValueError for one that is not registered."""
    named = by_name()
    for entry in ENTRIES:
        if asked in (entry.name, entry.schema):
            return named[entry.name]
    raise ValueError(f"no schema {asked!r}; `heartline schema --list` lists them")


def _text(entry: Entry) -> str:
    return files("heartline.schemas").joinpath(f"{entry.name}.json").read_text(encoding="utf-8")


def _print_list() -> None:
    listing = table(None, "schema", "produced by")
    for entry in sorted(ENTRIES, key=lambda e: e.name):
        listing.add_row(plain(entry.schema), plain(_sources(entry)))
    console().print(listing)


def _sources(entry: Entry) -> str:
    return ", ".join(
        "a file (heartline detect fit --out)" if source == "file" else _source(source)
        for source in entry.sources
    )


def _source(source: str) -> str:
    return source if source.startswith("GET ") else f"heartline {source} --json"
