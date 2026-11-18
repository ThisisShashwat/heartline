"""Small temporary tables from Python values, with no numpy.

DuckDB's Python functions and its Python-object scans need numpy, which heartline does not depend
on. A list of rows goes in as one JSON text instead, which `from_json` turns back into a column of
lists: 200,000 keys load in under a second.
"""

import json

import duckdb


def create_table(
    cursor: duckdb.DuckDBPyConnection, name: str, columns: list[str], rows: list[list[str | None]]
) -> None:
    """`CREATE TEMP TABLE name` with the VARCHAR `columns`, filled from `rows`, each a list of as
    many strings (or None) as there are columns."""
    picks = ", ".join(f"t[{n}] AS {column}" for n, column in enumerate(columns, 1))
    cursor.execute(
        f"CREATE TEMP TABLE {name} AS SELECT {picks} "
        "FROM (SELECT unnest(from_json(?::JSON, '[[\"VARCHAR\"]]')) AS t)",
        [json.dumps(rows)],
    )
